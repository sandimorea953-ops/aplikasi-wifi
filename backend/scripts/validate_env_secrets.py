import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings

s = get_settings()

def mask(val: str | None) -> str:
    if not val:
        return "[NOT_CONFIGURED]"
    h = hashlib.sha256(val.encode()).hexdigest()[:8]
    return f"[CONFIGURED len={len(val)} sha256={h}]"

def mask_phone(phone: str | None) -> str:
    if not phone:
        return "[NOT_CONFIGURED]"
    digits = re.sub(r"\D", "", phone)
    if len(digits) >= 8:
        return f"{digits[:3]}***{digits[-4:]}"
    return f"{digits[:2]}***"

print("--- AUDIT CONFIGURATION (SAFE) ---")
print("meta_app_id:                  ", s.meta_app_id or "[NOT_CONFIGURED]")
print("meta_app_secret:              ", mask(s.meta_app_secret.get_secret_value() if s.meta_app_secret else None))
print("meta_waba_id:                 ", s.meta_waba_id or "[NOT_CONFIGURED]")
print("meta_phone_number_id:         ", s.meta_phone_number_id or "[NOT_CONFIGURED]")
print("meta_access_token:            ", mask(s.meta_access_token.get_secret_value() if s.meta_access_token else None))
print("meta_verify_token:            ", mask(s.meta_verify_token.get_secret_value() if s.meta_verify_token else None))
print("meta_test_sender_e164:        ", mask_phone(s.meta_test_sender_e164))
allowlist = [mask_phone(p) for p in (s.meta_test_recipient_allowlist or [])]
print("meta_test_recipient_allowlist:", allowlist)
print("meta_provider_mode:           ", s.meta_provider_mode)
print("meta_pilot_max_replies:       ", s.meta_pilot_max_replies)

