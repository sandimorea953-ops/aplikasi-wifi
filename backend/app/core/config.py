from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        env_prefix="BICONNECT_",
        extra="ignore",
    )

    app_name: str = "BiConnect API"
    environment: Literal["development", "test", "production"] = "development"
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
    ruijie_open_api_bootstrap_marker: SecretStr | None = None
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
    meta_app_id: str | None = None
    meta_waba_id: str | None = None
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
    midtrans_enabled: bool = False
    midtrans_mode: Literal["sandbox"] = "sandbox"
    midtrans_server_key: SecretStr | None = None
    midtrans_timeout_seconds: float = Field(default=5, gt=0, le=15)
    doku_mock_enabled: bool = False
    doku_mock_webhook_secret: SecretStr | None = None
    doku_mode: Literal["sandbox"] = "sandbox"
    doku_checkout_client_id: SecretStr | None = None
    doku_checkout_secret_key: SecretStr | None = None
    doku_checkout_access_confirmed: bool = False
    doku_checkout_enabled: bool = True
    doku_snap_client_id: SecretStr | None = None
    doku_snap_client_secret: SecretStr | None = None
    doku_snap_private_key: SecretStr | None = None
    doku_snap_merchant_id: SecretStr | None = None
    doku_snap_access_confirmed: bool = False
    doku_snap_enabled: bool = False
    doku_bri_va_enabled: bool = True
    doku_bjb_va_enabled: bool = True
    doku_paychat_enabled: bool = False
    doku_sandbox_base_url: str = "https://api-sandbox.doku.com"
    doku_notification_url: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
