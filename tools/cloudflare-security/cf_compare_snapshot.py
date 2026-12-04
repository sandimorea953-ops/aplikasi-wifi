"""Compare a live read-only Cloudflare snapshot against cloudflare_rules_free.json without mutating production."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

TOOL_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOL_DIR.parent.parent
if str(TOOL_DIR) not in sys.path:
    sys.path.insert(0, str(TOOL_DIR))

from cf_validate_and_apply import DEFAULT_CONFIG  # noqa: E402
from test_rules_compatibility import matches_expression  # noqa: E402

DEFAULT_SNAPSHOT = REPO_ROOT / ".private" / "cf_pre_change_snapshot.json"

CRITICAL_ENDPOINTS = [
    ("api.biconnect.click", "GET", "/health"),
    ("api.biconnect.click", "GET", "/packages"),
    ("api.biconnect.click", "POST", "/orders"),
    ("api.biconnect.click", "GET", "/orders/550e8400-e29b-41d4-a716-446655440000"),
    ("api.biconnect.click", "POST", "/payments/orders/550e8400-e29b-41d4-a716-446655440000/qris"),
    ("api.biconnect.click", "POST", "/payments/midtrans/webhook"),
    ("api.biconnect.click", "POST", "/api/v1/payments/doku/notify"),
    ("api.biconnect.click", "POST", "/api/v1/payments/doku/snap-va/notify"),
    ("api.biconnect.click", "POST", "/checkout/notifications"),
    ("api.biconnect.click", "POST", "/doku/webhook"),
    ("api.biconnect.click", "POST", "/doku/notify"),
    ("api.biconnect.click", "POST", "/doku/va/notifications"),
    ("api.biconnect.click", "POST", "/webhooks/api-co-id/native"),
    ("api.biconnect.click", "POST", "/webhooks/api-co-id"),
    ("api.biconnect.click", "POST", "/webhook/api-co-id/native"),
    ("api.biconnect.click", "GET", "/webhooks/meta"),
    ("api.biconnect.click", "POST", "/webhooks/meta"),
    ("api.biconnect.click", "POST", "/network-ai/telemetry/report"),
    ("admin.biconnect.click", "GET", "/"),
    ("admin.biconnect.click", "GET", "/assets/index-Dxx7vFFX.js"),
    ("admin.biconnect.click", "GET", "/api/admin/me"),
    ("admin.biconnect.click", "GET", "/api/admin/settings"),
    ("admin.biconnect.click", "GET", "/api/admin/overview"),
    ("admin.biconnect.click", "GET", "/api/admin/orders"),
    ("admin.biconnect.click", "GET", "/api/admin/payments"),
    ("admin.biconnect.click", "GET", "/api/admin/vouchers"),
    ("admin.biconnect.click", "GET", "/api/admin/vouchers/v-1/devices"),
    ("admin.biconnect.click", "GET", "/api/admin/inventory"),
    ("admin.biconnect.click", "GET", "/api/admin/voucher-recovery"),
    ("admin.biconnect.click", "GET", "/api/admin/ruijie-readiness"),
    ("admin.biconnect.click", "GET", "/api/admin/network-devices"),
    ("admin.biconnect.click", "GET", "/api/admin/network-clients"),
    ("admin.biconnect.click", "GET", "/api/admin/provisioning-jobs"),
    ("admin.biconnect.click", "GET", "/api/admin/deliveries"),
    ("admin.biconnect.click", "GET", "/api/admin/unbind-tickets"),
    ("admin.biconnect.click", "GET", "/api/admin/customer-vault-summary"),
    ("admin.biconnect.click", "GET", "/api/admin/ops-health-panel"),
]


def compare_snapshot(snapshot: dict, manifest: dict) -> dict:
    cf = snapshot.get("cloudflare_api") or {}
    if not cf.get("available"):
        raise ValueError("Snapshot does not contain authenticated cloudflare_api data.")

    settings = cf.get("settings") or {}
    recommended = manifest.get("recommended_zone_settings") or {}
    setting_diffs = []
    for key, target in recommended.items():
        current = settings.get(key)
        setting_diffs.append({
            "setting": key,
            "current": current,
            "proposed": target,
            "status": "ALIGNED" if current == target else "NEEDS_CHANGE",
        })

    hsts = (settings.get("security_header") or {}).get("strict_transport_security") or {}
    rulesets = cf.get("rulesets") or {}
    existing_waf = ((rulesets.get("http_request_firewall_custom") or {}).get("result") or {}).get("rules") or []
    existing_by_name = {r.get("description"): r for r in existing_waf if r.get("description")}

    waf_diffs = []
    for prop in manifest.get("waf_custom_rules", []):
        name = prop["name"]
        ex = existing_by_name.get(name)
        if not ex:
            waf_diffs.append({"name": name, "status": "MISSING_IN_PROD", "existing_id": None})
        elif ex.get("expression", "").strip() == prop["expression"].strip() and ex.get("enabled") == prop["enabled"]:
            waf_diffs.append({"name": name, "status": "ALIGNED", "existing_id": ex.get("id")})
        else:
            waf_diffs.append({
                "name": name,
                "status": "UPGRADE_REQUIRED_REPLACE_IN_PLACE",
                "existing_id": ex.get("id"),
                "existing_version": ex.get("version"),
                "existing_expression": ex.get("expression"),
                "proposed_expression": prop["expression"],
            })

    extra_existing = [r.get("description") for r in existing_waf if r.get("description") not in {w["name"] for w in manifest.get("waf_custom_rules", [])}]

    cache_phase = rulesets.get("http_request_cache_settings") or {}
    existing_cache = ((cache_phase.get("result") or {}).get("rules") or []) if "result" in cache_phase else []
    rate_phase = rulesets.get("http_ratelimit") or {}
    existing_rate = ((rate_phase.get("result") or {}).get("rules") or []) if "result" in rate_phase else []

    existing_conflicts = []
    proposed_conflicts = []
    for host, method, path in CRITICAL_ENDPOINTS:
        for r in existing_waf:
            if r.get("enabled", True) and matches_expression(r["expression"], host, method, path):
                existing_conflicts.append({"rule": r.get("description"), "host": host, "method": method, "path": path})
        for r in manifest.get("waf_custom_rules", []):
            if r.get("enabled", True) and matches_expression(r["expression"], host, method, path):
                proposed_conflicts.append({"rule": r["name"], "host": host, "method": method, "path": path})

    return {
        "snapshot_generated_at_utc": snapshot.get("generated_at_utc"),
        "zone": cf.get("zone"),
        "dns_records": cf.get("dns_records") or [],
        "ssl_mode": settings.get("ssl"),
        "hsts_enabled": bool(hsts.get("enabled")),
        "hsts_max_age": hsts.get("max_age"),
        "token_verification_in_snapshot": cf.get("token_verification") or {"available": False},
        "bot_management_in_snapshot": cf.get("bot_management") or {"available": False},
        "security_events_in_snapshot": cf.get("security_events_24h") or {"available": False},
        "setting_diffs": setting_diffs,
        "waf_custom_rules_existing_count": len(existing_waf),
        "waf_custom_rules_proposed_count": len(manifest.get("waf_custom_rules", [])),
        "waf_diffs": waf_diffs,
        "extra_existing_waf_rules": extra_existing,
        "cache_rules_existing_count": len(existing_cache),
        "cache_rules_entrypoint_status": "absent_404" if cache_phase.get("http_error") == 404 else "present",
        "rate_limit_rules_existing_count": len(existing_rate),
        "rate_limit_entrypoint_status": "absent_404" if rate_phase.get("http_error") == 404 else "present",
        "existing_waf_conflicts_on_critical_routes": existing_conflicts,
        "proposed_waf_conflicts_on_critical_routes": proposed_conflicts,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare Cloudflare live snapshot against BiConnect Free rules manifest")
    parser.add_argument("--snapshot", default=str(DEFAULT_SNAPSHOT))
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    args = parser.parse_args()

    snap = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    manifest = json.loads(Path(args.config).read_text(encoding="utf-8"))
    result = compare_snapshot(snap, manifest)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
