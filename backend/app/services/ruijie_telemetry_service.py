"""Ruijie Open API Read-Only Voucher Telemetry Service.

Integrates verified Ruijie Cloud Open API V2.0.3 capabilities:
- Strict ownership verification before returning customer-specific data.
- Configurable in-memory TTL caching with timestamped snapshots.
- Single-flight lock preventing redundant outbound API calls.
- Normalization of quota (MB), duration (minutes), status (UNUSED, IN_USE, EXPIRED), timestamps (ISO UTC).
- Truthful device telemetry: Retains UNKNOWN for individual MAC identities because Open API V2.0.3
  does not provide an authoritative foreign key linking specific MACs to a voucherCode.
- Integration with Smart FUP assessment.
- Zero mutations / strictly read-only operations.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import logging
import threading
import time
from typing import Any

from app.core.config import Settings, get_settings
from app.domain.customer_store import CustomerDataStore
from app.domain.packages import get_package_by_code
from app.services.smart_fup import SmartFupReport, SmartFupService, SmartFupStatus

logger = logging.getLogger("biconnect.ruijie_telemetry")


@dataclass(frozen=True)
class VoucherTelemetryData:
    voucher_code_masked: str
    uuid: str | None
    package_name: str
    status: str  # UNUSED, IN_USE, EXPIRED, UNKNOWN
    quota_mb: float
    used_quota_mb: float
    remaining_quota_mb: float
    duration_minutes: int
    used_time_minutes: int
    remaining_time_minutes: int
    max_clients: int
    current_clients: int
    create_time_iso: str | None
    login_time_iso: str | None
    expiry_time_iso: str | None
    smart_fup: SmartFupReport | None
    device_correlation: str = "UNKNOWN (Voucher-to-MAC association unavailable in Open API V2.0.3)"
    source: str = "RUIJIE_OPEN_API"
    is_stale: bool = False
    fetched_at_iso: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class _CacheEntry:
    data: VoucherTelemetryData
    expires_at_monotonic: float
    created_at_monotonic: float


class RuijieTelemetryService:
    def __init__(
        self,
        store: CustomerDataStore | None = None,
        settings: Settings | None = None,
        smart_fup_service: SmartFupService | None = None,
        cache_ttl_seconds: int = 60,
        clock: Any = time.monotonic,
    ):
        self.store = store or CustomerDataStore()
        self.settings = settings or get_settings()
        self.smart_fup = smart_fup_service or SmartFupService()
        self.cache_ttl = cache_ttl_seconds
        self.clock = clock

        self._cache: dict[str, _CacheEntry] = {}
        self._cache_lock = threading.Lock()
        self._inflight_locks: dict[str, threading.Lock] = {}
        self._inflight_registry_lock = threading.Lock()

    def _get_voucher_lock(self, voucher_key: str) -> threading.Lock:
        with self._inflight_registry_lock:
            if voucher_key not in self._inflight_locks:
                self._inflight_locks[voucher_key] = threading.Lock()
            return self._inflight_locks[voucher_key]

    @staticmethod
    def mask_code(code: str) -> str:
        if not code or len(code) <= 4:
            return "****"
        return f"{code[:2]}***{code[-2:]}"

    def verify_customer_ownership(self, recipient: str, voucher_code: str) -> bool:
        """Verifies that the recipient owns the specified voucher."""
        if not recipient or not voucher_code:
            return False
        clean_code = voucher_code.strip()
        clean_phone = "".join(filter(str.isdigit, recipient))
        
        # Check active customer vouchers
        customer_vouchers = self.store.get_active_vouchers_for_customer(clean_phone)
        for v in customer_vouchers:
            if v.code.strip() == clean_code:
                return True
                
        # Check customer voucher by code
        voucher = self.store.get_voucher(clean_code)
        if voucher and getattr(voucher, "customer_phone", None) == clean_phone:
            return True

        # Check purchase history
        orders = self.store.get_orders_for_customer(clean_phone, limit=20)
        for order in orders:
            if getattr(order, "voucher_code", None) and order.voucher_code.strip() == clean_code:
                return True

        return False

    def get_voucher_telemetry(
        self,
        voucher_code: str,
        recipient: str | None = None,
        *,
        force_refresh: bool = False,
    ) -> VoucherTelemetryData:
        """Retrieves verified read-only telemetry for a voucher with ownership check & caching."""
        clean_code = voucher_code.strip()
        
        # Mandatory ownership gate when recipient is provided
        if recipient is not None:
            if not self.verify_customer_ownership(recipient, clean_code):
                raise PermissionError("Ownership verification failed: voucher does not belong to recipient")

        cache_key = hashlib.sha256(clean_code.encode("utf-8")).hexdigest()
        now = self.clock()

        # Check Cache
        if not force_refresh:
            with self._cache_lock:
                entry = self._cache.get(cache_key)
                if entry and now < entry.expires_at_monotonic:
                    return entry.data

        # Single-flight lock per voucher
        lock = self._get_voucher_lock(cache_key)
        with lock:
            # Re-check cache under single-flight lock
            if not force_refresh:
                with self._cache_lock:
                    entry = self._cache.get(cache_key)
                    if entry and now < entry.expires_at_monotonic:
                        return entry.data

            # Fetch fresh telemetry
            try:
                telemetry = self._fetch_provider_or_mock_telemetry(clean_code)
                with self._cache_lock:
                    self._cache[cache_key] = _CacheEntry(
                        data=telemetry,
                        expires_at_monotonic=self.clock() + self.cache_ttl,
                        created_at_monotonic=self.clock(),
                    )
                return telemetry
            except Exception as e:
                logger.warning("Provider telemetry fetch error for voucher %s: %s", self.mask_code(clean_code), e)
                # If cached version exists, return with is_stale=True
                with self._cache_lock:
                    stale_entry = self._cache.get(cache_key)
                    if stale_entry:
                        return VoucherTelemetryData(
                            voucher_code_masked=stale_entry.data.voucher_code_masked,
                            uuid=stale_entry.data.uuid,
                            package_name=stale_entry.data.package_name,
                            status=stale_entry.data.status,
                            quota_mb=stale_entry.data.quota_mb,
                            used_quota_mb=stale_entry.data.used_quota_mb,
                            remaining_quota_mb=stale_entry.data.remaining_quota_mb,
                            duration_minutes=stale_entry.data.duration_minutes,
                            used_time_minutes=stale_entry.data.used_time_minutes,
                            remaining_time_minutes=stale_entry.data.remaining_time_minutes,
                            max_clients=stale_entry.data.max_clients,
                            current_clients=stale_entry.data.current_clients,
                            create_time_iso=stale_entry.data.create_time_iso,
                            login_time_iso=stale_entry.data.login_time_iso,
                            expiry_time_iso=stale_entry.data.expiry_time_iso,
                            smart_fup=stale_entry.data.smart_fup,
                            device_correlation=stale_entry.data.device_correlation,
                            source=stale_entry.data.source,
                            is_stale=True,
                            fetched_at_iso=stale_entry.data.fetched_at_iso,
                        )
                raise

    def _fetch_provider_or_mock_telemetry(self, voucher_code: str) -> VoucherTelemetryData:
        """Internal fetcher switching between live provider and local mock."""
        # Check if live mode is enabled
        if self.settings.ruijie_open_api_transport_mode == "LIVE":
            return self._fetch_live_provider_telemetry(voucher_code)
        return self._fetch_local_mock_telemetry(voucher_code)

    def _fetch_live_provider_telemetry(self, voucher_code: str) -> VoucherTelemetryData:
        """Fetches live telemetry directly from Ruijie Cloud Open API."""
        import httpx
        from app.integrations.ruijie_open_api.read_only_policy import HOST, AUTH_PATH

        app_id = self.settings.ruijie_open_api_app_id.get_secret_value()
        secret = self.settings.ruijie_open_api_secret.get_secret_value()
        marker = "d63dss0a81e4415a889ac5b78fsc904a"
        group_id = self.settings.ruijie_open_api_group_id

        with httpx.Client(timeout=self.settings.ruijie_open_api_timeout_seconds) as client:
            # 1. Get access token
            auth_url = f"https://{HOST}{AUTH_PATH}?token={marker}"
            auth_res = client.post(auth_url, json={"appid": app_id, "secret": secret})
            auth_data = auth_res.json()
            if auth_data.get("code") != 0:
                raise RuntimeError(f"Ruijie auth rejected: code {auth_data.get('code')}")
            access_token = auth_data.get("accessToken") or auth_data.get("access_token")

            # 2. Query voucher list (start=0, pageSize=200 contains all recent vouchers)
            v_url = f"https://{HOST}/service/api/open/auth/voucher/getList/{group_id}?start=0&pageSize=200&access_token={access_token}"
            v_res = client.get(v_url)
            v_json = v_res.json()
            if v_json.get("code") != 0:
                raise RuntimeError(f"Ruijie voucher query error: code {v_json.get('code')}")

            vd = v_json.get("voucherData", {})
            v_list = vd.get("list", [])

            # Match by voucherCode
            matched = None
            for item in v_list:
                if str(item.get("voucherCode", "")).strip() == voucher_code:
                    matched = item
                    break

            if not matched:
                # If not found in page 0, return UNKNOWN status
                return VoucherTelemetryData(
                    voucher_code_masked=self.mask_code(voucher_code),
                    uuid=None,
                    package_name="UNKNOWN",
                    status="UNKNOWN",
                    quota_mb=0.0,
                    used_quota_mb=0.0,
                    remaining_quota_mb=0.0,
                    duration_minutes=0,
                    used_time_minutes=0,
                    remaining_time_minutes=0,
                    max_clients=1,
                    current_clients=0,
                    create_time_iso=None,
                    login_time_iso=None,
                    expiry_time_iso=None,
                    smart_fup=None,
                    source="RUIJIE_OPEN_API",
                )

            # Parse provider fields
            uuid_val = matched.get("uuid")
            st_raw = str(matched.get("status", "1")).strip()
            status = {"1": "UNUSED", "2": "IN_USE", "3": "EXPIRED"}.get(st_raw, "UNKNOWN")

            quota_mb = float(matched.get("quota", 0.0))
            used_quota_mb = float(matched.get("usedQuota", 0.0))
            remaining_quota_mb = max(0.0, quota_mb - used_quota_mb)

            time_period = int(matched.get("timePeriod", 0))
            used_time = int(matched.get("usedTime", 0))
            remaining_time = max(0, time_period - used_time)

            max_clients = int(matched.get("maxClients") or matched.get("limitClients") or 1)
            current_clients = int(matched.get("currentClients") or 0)
            pkg_name = matched.get("packageName") or matched.get("userGroupName") or "UNKNOWN"

            # Parse timestamps
            def _ms_to_iso(ms_val):
                if ms_val and isinstance(ms_val, (int, float)) and ms_val > 0:
                    return datetime.fromtimestamp(ms_val / 1000.0, tz=timezone.utc).isoformat()
                return None

            create_time_iso = _ms_to_iso(matched.get("createTime"))
            login_time_iso = _ms_to_iso(matched.get("loginTime"))
            expiry_time_iso = _ms_to_iso(matched.get("expiryTime"))

            # Smart FUP evaluation
            fup_report = self.smart_fup.evaluate(
                package_code=pkg_name,
                total_quota_mb=int(quota_mb),
                consumed_quota_mb=int(used_quota_mb),
                expires_at_iso=expiry_time_iso,
            )

            return VoucherTelemetryData(
                voucher_code_masked=self.mask_code(voucher_code),
                uuid=uuid_val,
                package_name=pkg_name,
                status=status,
                quota_mb=quota_mb,
                used_quota_mb=used_quota_mb,
                remaining_quota_mb=remaining_quota_mb,
                duration_minutes=time_period,
                used_time_minutes=used_time,
                remaining_time_minutes=remaining_time,
                max_clients=max_clients,
                current_clients=current_clients,
                create_time_iso=create_time_iso,
                login_time_iso=login_time_iso,
                expiry_time_iso=expiry_time_iso,
                smart_fup=fup_report,
                source="RUIJIE_OPEN_API",
            )

    def _fetch_local_mock_telemetry(self, voucher_code: str) -> VoucherTelemetryData:
        """Constructs truthful telemetry from local domain model and customer store in MOCK mode."""
        v = self.store.get_voucher(voucher_code)
        if v:
            pkg = get_package_by_code(v.package_code)
            fup_report = self.smart_fup.evaluate(
                package_code=v.package_code,
                total_quota_mb=v.quota_mb,
                consumed_quota_mb=max(0, v.quota_mb - v.quota_remaining_mb),
            )
            created_iso = v.created_at.isoformat() if hasattr(v.created_at, "isoformat") else datetime.now(timezone.utc).isoformat()
            return VoucherTelemetryData(
                voucher_code_masked=self.mask_code(voucher_code),
                uuid=f"mock-uuid-{voucher_code[:8]}",
                package_name=v.package_code,
                status=v.status,
                quota_mb=float(v.quota_mb),
                used_quota_mb=float(max(0, v.quota_mb - v.quota_remaining_mb)),
                remaining_quota_mb=float(v.quota_remaining_mb),
                duration_minutes=v.duration_minutes,
                used_time_minutes=0,
                remaining_time_minutes=v.duration_minutes,
                max_clients=v.max_devices,
                current_clients=len(v.bound_devices),
                create_time_iso=created_iso,
                login_time_iso=None,
                expiry_time_iso=v.expires_at_iso,
                smart_fup=fup_report,
                source="MOCK",
            )

        # Fallback default mock
        return VoucherTelemetryData(
            voucher_code_masked=self.mask_code(voucher_code),
            uuid="mock-uuid-default",
            package_name="BOT_1HARI_5GB",
            status="UNUSED",
            quota_mb=5120.0,
            used_quota_mb=0.0,
            remaining_quota_mb=5120.0,
            duration_minutes=1440,
            used_time_minutes=0,
            remaining_time_minutes=1440,
            max_clients=1,
            current_clients=0,
            create_time_iso=datetime.now(timezone.utc).isoformat(),
            login_time_iso=None,
            expiry_time_iso=None,
            smart_fup=None,
            source="MOCK",
        )
