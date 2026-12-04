from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
import re
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BOT_NUMBER_E164 = "6285121114667"
APPROVED_TEST_CUSTOMER_E164 = "6285899221961"
REVOKED_TEST_CUSTOMERS_E164 = frozenset({"62895618314660"})

REQUIRED_SAFE_STAGING_ENV: dict[str, str] = {
    "BICONNECT_STOP_SALE_ENABLED": "true",
    "BICONNECT_LIVE_WRITES_DISABLED": "true",
    "BICONNECT_DOKU_MODE": "sandbox",
    "BICONNECT_RUIJIE_MODE": "mock",
    "BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED": "false",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(
            Path(__file__).resolve().parents[3] / ".env",  # root workspace .env (lowest file precedence)
            Path(__file__).resolve().parents[2] / ".env",  # backend/.env
            Path(__file__).resolve().parents[2] / ".private" / "ruijie_api.env",  # backend .private/ruijie_api.env
            Path(__file__).resolve().parents[3] / ".private" / "ruijie_api.env",  # root .private/ruijie_api.env (highest file precedence)
        ),
        env_file_encoding="utf-8",
        env_prefix="BICONNECT_",
        extra="ignore",
    )

    app_name: str = "BiConnect API"
    environment: Literal["development", "staging", "test", "production"] = "development"
    catalog_mode: Literal["BOT", "LEGACY"] | None = None
    database_url: SecretStr | None = None
    order_api_key: SecretStr | None = None
    hotspot_encryption_key: SecretStr | None = None
    redis_url: SecretStr | None = None
    ruijie_base_url: str | None = None
    ruijie_api_key: SecretStr | None = None
    ruijie_mode: Literal["mock", "production"] = "mock"
    ruijie_mock_enabled: bool = False
    ruijie_mock_encryption_key: SecretStr | None = None
    ruijie_production_enabled: bool = False
    ruijie_expected_gateway_model: str = "EG310GH-P-E"
    ruijie_open_api_transport_mode: Literal["MOCK", "LIVE"] = "MOCK"
    ruijie_open_api_approval_reference: str | None = None
    ruijie_open_api_readonly_enabled: bool = False
    ruijie_open_api_app_id: SecretStr | None = None
    ruijie_open_api_secret: SecretStr | None = None
    ruijie_open_api_bootstrap_marker: SecretStr | None = Field(
        default=SecretStr("d63dss0a81e4415a889ac5b78fsc904a"),
        validation_alias=AliasChoices(
            "BICONNECT_RUIJIE_OPEN_API_BOOTSTRAP_MARKER",
            "RUIJIE_OPEN_API_BOOTSTRAP_MARKER",
            "ruijie_open_api_bootstrap_marker",
        ),
    )
    ruijie_open_api_expected_tenant_id: str | None = None
    ruijie_open_api_group_id: int = 8141116
    ruijie_open_api_group_name: str = "BiConnect"
    ruijie_open_api_region: str = "Asia/Jakarta"
    ruijie_open_api_timeout_seconds: float = Field(default=5, gt=0, le=15)
    ruijie_open_api_token_ttl_seconds: int = Field(default=3600, ge=60, le=2592000)
    ruijie_voucher_unbind_enabled: bool = False
    session_recovery_mock_enabled: bool = False
    bridge_enabled: bool = False
    bridge_internal_key: SecretStr | None = None
    meta_test_sender_e164: str | None = None
    bot_simulator_enabled: bool = False
    bot_legacy_account_test_enabled: bool = False
    bot_simulator_key: SecretStr | None = None
    bot_encryption_key: SecretStr | None = None
    bot_ownership_secret: SecretStr | None = None
    meta_webhook_test_enabled: bool = False
    api_co_id_mode: Literal['MOCK', 'PILOT', 'LIVE'] = 'MOCK'
    api_co_id_native_enabled: bool = False
    api_co_id_native_webhook_mode: Literal['OFF', 'CAPTURE', 'PILOT'] = 'OFF'
    api_co_id_meta_phone_number_id: SecretStr | None = None
    api_co_id_polling_mode: Literal['OFF', 'PILOT'] = 'OFF'
    api_co_id_api_key: SecretStr | None = None
    api_co_id_webhook_secret: SecretStr | None = None
    api_co_id_queue_key: SecretStr | None = None
    api_co_id_pilot_database_path: str | None = None
    api_co_id_pilot_stop_file: str | None = None
    api_co_id_test_recipient: SecretStr | None = None
    api_co_id_phone_number_id: str | None = None
    api_co_id_sender_e164: SecretStr | None = None
    api_co_id_approval_reference: str | None = None
    api_co_id_consent_reference: str | None = None
    api_co_id_expires_at: str | None = None
    api_co_id_pilot_max_replies: int = Field(default=3, ge=1, le=50)
    api_co_id_outbound_limit_mode: Literal['LIMITED_PILOT', 'UNLIMITED'] = 'LIMITED_PILOT'
    api_co_id_customer_rate_limit_per_minute: int = Field(default=20, ge=1, le=1000)
    api_co_id_customer_burst_limit: int = Field(default=5, ge=1, le=200)
    api_co_id_global_rate_limit_per_second: float = Field(default=10.0, ge=0.5, le=200.0)
    api_co_id_cost_alert_threshold: int = Field(default=500, ge=10, le=100000)
    meta_app_secret: SecretStr | None = None
    meta_verify_token: SecretStr | None = None
    # Restricted official Meta test-number pilot; never enables commerce or H-1.
    meta_provider_mode: Literal['MOCK', 'PILOT'] = 'MOCK'
    meta_pilot_enabled: bool = False
    meta_interactive_enabled: bool = False
    meta_app_id: str | None = None
    meta_waba_id: str | None = None

    # M29/M32 - WhatsApp Direct Adapter (Legacy POC) & Official Staging Isolation
    direct_adapter_enabled: bool = False
    direct_adapter_url: str = "http://127.0.0.1:8788"
    direct_adapter_api_key: SecretStr | None = None
    direct_adapter_hmac_secret: SecretStr | None = None
    experimental_baileys_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED",
            "EXPERIMENTAL_BAILEYS_ENABLED",
            "experimental_baileys_enabled",
        ),
    )
    baileys_bot_catalog_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "BICONNECT_BAILEYS_BOT_CATALOG_ENABLED",
            "BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT",
            "baileys_bot_catalog_enabled",
        ),
    )
    baileys_live_outbound_authorized: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "BICONNECT_BAILEYS_LIVE_OUTBOUND_AUTHORIZED",
            "baileys_live_outbound_authorized",
        ),
    )
    whatsapp_provider: Literal["meta_cloud", "api_co_id", "baileys", "mock"] = Field(
        default="meta_cloud",
        validation_alias=AliasChoices(
            "WHATSAPP_PROVIDER",
            "BICONNECT_WHATSAPP_PROVIDER",
            "whatsapp_provider",
        ),
    )
    trial_recipient_allow_production: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "BICONNECT_TRIAL_RECIPIENT_ALLOW_PRODUCTION",
            "TRIAL_RECIPIENT_ALLOW_PRODUCTION",
            "trial_recipient_allow_production",
        ),
    )
    direct_adapter_test_sender: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "BICONNECT_DIRECT_ADAPTER_TEST_SENDER",
            "DIRECT_ADAPTER_TEST_SENDER",
            "direct_adapter_test_sender",
        ),
    )
    direct_adapter_test_recipient: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "BICONNECT_DIRECT_ADAPTER_TEST_RECIPIENT",
            "DIRECT_ADAPTER_TEST_RECIPIENT",
            "direct_adapter_test_recipient",
        ),
    )
    api_co_id_staging_webhook_url: str | None = None
    meta_staging_webhook_url: str | None = None
    pilot_customer_allowlist: list[str] = Field(default_factory=list)
    meta_phone_number_id: str | None = None
    meta_access_token: SecretStr | None = None
    meta_graph_api_version: str | None = None
    meta_test_recipient_allowlist: list[str] = Field(default_factory=list)
    meta_sender_kind: Literal['UNVERIFIED', 'META_TEST_NUMBER'] = 'UNVERIFIED'
    meta_eligibility_status: Literal['UNVERIFIED', 'VERIFIED_INDEPENDENT', 'INELIGIBLE'] = 'UNVERIFIED'
    meta_eligibility_reference: str | None = None
    meta_pilot_approval_reference: str | None = None
    meta_pilot_consent_reference: str | None = None
    meta_pilot_expires_at: str | None = None
    meta_pilot_max_replies: int = Field(default=5, ge=1, le=10)
    meta_pilot_database_url: SecretStr | None = None
    meta_pilot_encryption_key: SecretStr | None = None
    meta_pilot_identity_key: SecretStr | None = None
    meta_pilot_timeout_seconds: float = Field(default=5, gt=0, le=15)
    m7_mock_daily_budget: int = Field(default=1000,ge=1,le=5000)
    m7_mock_min_poll_seconds: int = Field(default=60,ge=15,le=3600)
    m7_stock_alert_threshold: int = Field(default=2,ge=0,le=100)
    admin_enabled: bool = False
    admin_username: str | None = None
    admin_password_hash: SecretStr | None = None
    admin_data_mode: Literal["operational", "demo"] = "operational"
    admin_allowed_origins: list[str] = Field(default_factory=list)
    admin_simulator_enabled: bool = False
    midtrans_enabled: bool = False
    midtrans_mode: Literal["sandbox"] = "sandbox"
    midtrans_server_key: SecretStr | None = None
    midtrans_timeout_seconds: float = Field(default=5, gt=0, le=15)
    doku_mock_enabled: bool = False
    doku_mock_webhook_secret: SecretStr | None = None
    doku_mode: Literal["sandbox"] = Field(
        default="sandbox",
        validation_alias=AliasChoices("BICONNECT_DOKU_MODE", "DOKU_MODE", "doku_mode"),
    )
    doku_checkout_client_id: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("BICONNECT_DOKU_CHECKOUT_CLIENT_ID", "DOKU_CHECKOUT_CLIENT_ID", "doku_checkout_client_id"),
    )
    doku_checkout_secret_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("BICONNECT_DOKU_CHECKOUT_SECRET_KEY", "DOKU_CHECKOUT_SECRET_KEY", "doku_checkout_secret_key"),
    )
    doku_checkout_access_confirmed: bool = Field(
        default=False,
        validation_alias=AliasChoices("BICONNECT_DOKU_CHECKOUT_ACCESS_CONFIRMED", "DOKU_CHECKOUT_ACCESS_CONFIRMED", "doku_checkout_access_confirmed"),
    )
    doku_checkout_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices("BICONNECT_DOKU_CHECKOUT_ENABLED", "DOKU_CHECKOUT_ENABLED", "doku_checkout_enabled"),
    )
    doku_snap_client_id: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("BICONNECT_DOKU_SNAP_CLIENT_ID", "DOKU_SNAP_CLIENT_ID", "doku_snap_client_id"),
    )
    doku_snap_client_secret: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("BICONNECT_DOKU_SNAP_CLIENT_SECRET", "DOKU_SNAP_CLIENT_SECRET", "doku_snap_client_secret"),
    )
    doku_snap_private_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("BICONNECT_DOKU_SNAP_PRIVATE_KEY", "DOKU_SNAP_PRIVATE_KEY", "doku_snap_private_key"),
    )
    doku_snap_merchant_id: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("BICONNECT_DOKU_SNAP_MERCHANT_ID", "DOKU_SNAP_MERCHANT_ID", "doku_snap_merchant_id"),
    )
    doku_snap_access_confirmed: bool = Field(
        default=False,
        validation_alias=AliasChoices("BICONNECT_DOKU_SNAP_ACCESS_CONFIRMED", "DOKU_SNAP_ACCESS_CONFIRMED", "doku_snap_access_confirmed"),
    )
    doku_snap_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices("BICONNECT_DOKU_SNAP_ENABLED", "DOKU_SNAP_ENABLED", "doku_snap_enabled"),
    )
    doku_bri_va_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("BICONNECT_DOKU_BRI_VA_ENABLED", "DOKU_BRI_VA_ENABLED", "doku_bri_va_enabled"),
    )
    doku_bjb_va_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("BICONNECT_DOKU_BJB_VA_ENABLED", "DOKU_BJB_VA_ENABLED", "doku_bjb_va_enabled"),
    )
    doku_paychat_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices("BICONNECT_DOKU_PAYCHAT_ENABLED", "DOKU_PAYCHAT_ENABLED", "doku_paychat_enabled"),
    )
    doku_sandbox_base_url: str = Field(
        default="https://api-sandbox.doku.com",
        validation_alias=AliasChoices("BICONNECT_DOKU_SANDBOX_BASE_URL", "DOKU_SANDBOX_BASE_URL", "doku_sandbox_base_url"),
    )
    doku_notification_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("BICONNECT_DOKU_NOTIFICATION_URL", "DOKU_NOTIFICATION_URL", "doku_notification_url"),
    )
    doku_production_enabled: bool = False
    doku_production_base_url: str = "https://api.doku.com"

    # Mayar Payment Gateway Integration
    mayar_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices("BICONNECT_MAYAR_ENABLED", "MAYAR_ENABLED", "mayar_enabled"),
    )
    mayar_mode: Literal["sandbox", "production", "mock"] = Field(
        default="sandbox",
        validation_alias=AliasChoices("BICONNECT_MAYAR_MODE", "MAYAR_MODE", "mayar_mode"),
    )
    mayar_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("BICONNECT_MAYAR_API_KEY", "MAYAR_API_KEY", "mayar_api_key"),
    )
    mayar_webhook_token: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("BICONNECT_MAYAR_WEBHOOK_TOKEN", "MAYAR_WEBHOOK_TOKEN", "mayar_webhook_token"),
    )
    mayar_redirect_url: str | None = Field(
        default="https://wifi.biconnect.id/payment-finish",
        validation_alias=AliasChoices("BICONNECT_MAYAR_REDIRECT_URL", "MAYAR_REDIRECT_URL", "mayar_redirect_url"),
    )
    mayar_merchant_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices("BICONNECT_MAYAR_MERCHANT_ID", "MAYAR_MERCHANT_ID", "mayar_merchant_id"),
    )

    # SQLite Vault & Encryption Hardening
    vault_db_path: str | None = None
    sqlite_busy_timeout_ms: int = Field(default=10000, ge=1000, le=60000)
    sqlite_wal_enabled: bool = True
    voucher_encryption_key: SecretStr | None = None

    # Local Monitoring Agent (Phase I) & Operational Emergency Controls (Fail-Closed Defaults)
    local_agent_enabled: bool = False
    local_agent_tokens_json: SecretStr | None = None
    local_agent_rate_limit_per_minute: int = Field(default=30, ge=1, le=600)
    stop_sale_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("BICONNECT_STOP_SALE_ENABLED", "STOP_SALE_ENABLED", "stop_sale_enabled"),
    )
    live_writes_disabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("BICONNECT_LIVE_WRITES_DISABLED", "LIVE_WRITES_DISABLED", "live_writes_disabled"),
    )
    auto_replenishment_enabled: bool = False

    @model_validator(mode="after")
    def _enforce_fail_closed_safety_invariants(self) -> "Settings":
        if self.experimental_baileys_enabled:
            if not self.baileys_bot_catalog_enabled:
                if self.environment in ("staging", "production"):
                    raise ValueError(
                        "CONFIG_ERROR: EXPERIMENTAL_BAILEYS_FORBIDDEN_IN_STAGING_OR_PRODUCTION"
                    )
                sender_digits = re.sub(r"\D", "", self.direct_adapter_test_sender or "")
                if sender_digits == BOT_NUMBER_E164:
                    raise ValueError(
                        "CONFIG_ERROR: EXPERIMENTAL_BAILEYS_FORBIDDEN_FOR_BOT_NUMBER"
                    )
            else:
                if self.environment == "production" and not self.stop_sale_enabled:
                    raise ValueError("CONFIG_ERROR: BAILEYS_CATALOG_PRODUCTION_REQUIRES_STOP_SALE")
        if self.environment == "production" and not self.live_writes_disabled and not self.ruijie_production_enabled:
            raise ValueError(
                "CONFIG_ERROR: AMBIGUOUS_LIVE_WRITES_WITHOUT_RUIJIE_PRODUCTION"
            )
        return self

    def validate_safe_staging_posture(
        self,
        env_mapping: Mapping[str, str] | None = None,
        *,
        require_explicit_env: bool = True,
    ) -> tuple[bool, list[str]]:
        """Fail-closed verification of mandatory safety controls and explicit env flags."""
        issues: list[str] = []
        if not self.stop_sale_enabled:
            issues.append("BICONNECT_STOP_SALE_ENABLED must be true in safe staging/production posture.")
        if not self.live_writes_disabled:
            issues.append("BICONNECT_LIVE_WRITES_DISABLED must be true in safe staging/production posture.")
        if self.doku_mode != "sandbox" or self.doku_production_enabled:
            issues.append("DOKU must remain in sandbox mode with doku_production_enabled=false.")
        if (
            self.ruijie_mode != "mock"
            or self.ruijie_production_enabled
            or self.ruijie_open_api_transport_mode != "MOCK"
        ):
            issues.append("Ruijie must remain in mock mode with live writes/production disabled.")
        if self.experimental_baileys_enabled:
            issues.append("BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED must be false for official-channel readiness.")

        if require_explicit_env and env_mapping is not None:
            for key, expected in REQUIRED_SAFE_STAGING_ENV.items():
                actual = env_mapping.get(key)
                if actual is None or actual.strip() == "":
                    issues.append(f"Missing explicit safety environment variable: {key}={expected}")
                elif actual.strip().lower() != expected:
                    issues.append(f"Unsafe or ambiguous {key}: expected '{expected}', got '{actual.strip()}'")

        return len(issues) == 0, issues

    def validate_production_readiness(self) -> tuple[bool, list[str]]:
        """Validates mandatory production security & operational settings without leaking secrets."""
        issues: list[str] = []
        if not self.admin_enabled or not self.admin_username or self.admin_password_hash is None:
            issues.append("Admin credentials (BICONNECT_ADMIN_ENABLED, BICONNECT_ADMIN_USERNAME, BICONNECT_ADMIN_PASSWORD_HASH) missing.")
        if self.voucher_encryption_key is None or not self.voucher_encryption_key.get_secret_value().strip():
            issues.append("Voucher encryption key (BICONNECT_VOUCHER_ENCRYPTION_KEY) must be configured in production.")
        elif self.voucher_encryption_key.get_secret_value().strip() in (
            "biconnect-default-master-secret-2026",
            "biconnect_vault_salt_2026",
        ) or len(self.voucher_encryption_key.get_secret_value().strip()) < 16:
            issues.append("Insecure default or short voucher encryption key is forbidden in production.")
        if self.direct_adapter_enabled:
            api_key_val = self.direct_adapter_api_key.get_secret_value().strip() if self.direct_adapter_api_key else ""
            hmac_val = self.direct_adapter_hmac_secret.get_secret_value().strip() if self.direct_adapter_hmac_secret else ""
            if not api_key_val or api_key_val == "dev-direct-adapter-key-change-in-prod-0123456789" or len(api_key_val) < 16:
                issues.append("Direct adapter API key (BICONNECT_DIRECT_ADAPTER_API_KEY) must be non-default in production.")
            if not hmac_val or hmac_val == "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef" or len(hmac_val) < 32:
                issues.append("Direct adapter HMAC secret (BICONNECT_DIRECT_ADAPTER_HMAC_SECRET) must be non-default in production.")
        if self.api_co_id_native_enabled and (self.api_co_id_webhook_secret is None or not self.api_co_id_webhook_secret.get_secret_value().strip()):
            issues.append("API.CO.ID webhook secret (BICONNECT_API_CO_ID_WEBHOOK_SECRET) missing.")
        if self.doku_checkout_enabled and (self.doku_checkout_client_id is None or self.doku_checkout_secret_key is None):
            issues.append("DOKU Checkout client credentials missing.")
        if self.local_agent_enabled and (self.local_agent_tokens_json is None or not self.local_agent_tokens_json.get_secret_value().strip()):
            issues.append("Local monitoring agent enabled without BICONNECT_LOCAL_AGENT_TOKENS_JSON credentials.")
        return len(issues) == 0, issues


@lru_cache
def get_settings() -> Settings:
    return Settings()
