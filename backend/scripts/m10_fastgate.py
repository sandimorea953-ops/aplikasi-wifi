"""BiConnect M10 rapid offline gate. No provider calls, no outbound and no LIVE mode.

Run using backend/.venv/Scripts/python.exe backend/scripts/m10_fastgate.py.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))


def main():
    from app.core.config import Settings
    from app.integrations.whatsapp.api_co_id import ProviderProblem
    from app.integrations.whatsapp.api_co_id_native_webhook import (
        PendingWebhookEnvelope,
        envelope_gate,
    )

    settings = Settings()
    report = {
        "scope": "OFFLINE_READ_ONLY_NO_OUTBOUND",
        "webhook_mode": settings.api_co_id_native_webhook_mode,
        "native_enabled": settings.api_co_id_native_enabled,
        "sender_mode": settings.api_co_id_mode,
        "signing_secret_present": bool(settings.api_co_id_webhook_secret),
        "meta_phone_id_present": bool(settings.api_co_id_meta_phone_number_id),
        "live_adapter_installed": False,
        "official_provider_payload_live_verified": False,
        "outgoing_provider_id_to_wamid_verified": False,
    }
    try:
        envelope_gate(settings, PendingWebhookEnvelope())
        report["live_envelope_gate"] = "UNEXPECTEDLY_OPEN"
    except ProviderProblem:
        report["live_envelope_gate"] = "BLOCKED_AS_DESIGNED"

    result = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_native*.py"],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    output = result.stdout + "\n" + result.stderr
    counts = re.findall(r"Ran\s+(\d+)\s+tests?\s+in", output)
    report["tests_executed"] = int(counts[-1]) if counts else None
    report["tests_pass"] = result.returncode == 0 and bool(counts)
    report["next_blocker"] = (
        "CAPTURE_AWAITING_FRESH_AUTHORIZATION_AND_REAL_SIGNED_SAMPLE"
        if report["tests_pass"] and report["signing_secret_present"]
        else "CHECK_UNIT_TESTS_OR_WEBHOOK_SECRET"
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if not report["tests_pass"]:
        lines = [line for line in output.splitlines() if (
            line.startswith(("ERROR:", "FAIL:", "Ran ", "FAILED", "ImportError", "ModuleNotFoundError"))
        )]
        print("TEST_SUMMARY:", " | ".join(lines[:12]) or "See local unittest output")
    if not report["tests_pass"] or report["live_envelope_gate"] != "BLOCKED_AS_DESIGNED":
        return 1
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        # Do not print exception details: some library exceptions include connection strings.
        print(json.dumps({"status": "FAST_GATE_FAILED", "exception_type": type(exc).__name__}))
        raise SystemExit(2)
