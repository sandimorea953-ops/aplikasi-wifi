"""Validate, dry-run, staged-apply, or rollback BiConnect Cloudflare Free security rules.

Safety guarantees:
- Defaults to --dry-run (READ_ONLY / LOW_RISK local validation, zero network mutations).
- Refuses --apply unless --confirm-production-mutation AND --snapshot <file> are supplied.
- Enforces Free plan limits (<5 WAF custom rules, 0 active rate limit rules, no paid fields).
- Refuses HSTS, SSL mode changes (ssl='strict'), or Rate Limiting mutations in Stage A.
- Enforces live drift checks against --snapshot before applying so post-snapshot Cloudflare changes are never overwritten and non-BiConnect rules are always preserved.
- Sanitizes server read-only attributes (version, last_updated) before PUT and preserves existing BiConnect rule IDs for true in-place updates (zero duplicates).
- Supports per-stage deployment and per-stage rollback across A1a, A1b, A2, A3, A4, A5, or all.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import urllib.error
import urllib.request

CF_API_BASE = "https://api.cloudflare.com/client/v4"
PAID_ONLY_EXPR_MARKERS = ("cf.waf.score", "cf.bot_management.score", "http.response.code", " matches ")
ALLOWED_STAGE_A_SETTINGS = {"always_use_https", "min_tls_version", "tls_1_3", "automatic_https_rewrites", "browser_check"}
WRITABLE_RULE_FIELDS = (
    "id",
    "ref",
    "action",
    "action_parameters",
    "description",
    "enabled",
    "expression",
    "logging",
    "ratelimit",
    "exposed_credential_check",
)
VALID_STAGES = ("A1a", "A1b", "A2", "A3", "A4", "A5", "all")
STAGE_SETTINGS = {
    "A1a": ("always_use_https",),
    "A1b": ("min_tls_version",),
}
STAGE_WAF_RULE_NAME = {
    "A2": "BiConnect - Block Sensitive Files",
    "A3": "BiConnect - Block Unsafe Methods",
    "A4": "BiConnect - Block Restricted Paths on API Host",
}
STAGE_CACHE_RULE_NAME = {
    "A5": "BiConnect - API & Admin API No Cache",
}
TOOL_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG = TOOL_DIR / "cloudflare_rules_free.json"


class DriftDetectedError(RuntimeError):
    """Raised when live Cloudflare configuration drifted from the supplied snapshot."""


def validate_manifest(config: dict) -> list[str]:
    """Validate proposed Cloudflare Free Stage A manifest locally."""
    issues: list[str] = []
    if config.get("plan") != "free":
        issues.append("Config plan must remain 'free'.")

    for setting_key in config.get("recommended_zone_settings", {}):
        if setting_key not in ALLOWED_STAGE_A_SETTINGS:
            issues.append(f"Zone setting '{setting_key}' is forbidden in Stage A (no HSTS or ssl mode mutation).")

    waf_rules = config.get("waf_custom_rules", [])
    if len(waf_rules) > 5:
        issues.append(f"WAF custom rule count {len(waf_rules)} exceeds Cloudflare Free limit (5).")
    if len(waf_rules) == 5:
        issues.append("Must leave reserved WAF custom rule capacity (<5 rules).")

    seen_waf_names: set[str] = set()
    for idx, rule in enumerate(waf_rules):
        expr = str(rule.get("expression", ""))
        name = str(rule.get("name", f"rule-{idx}"))
        if name in seen_waf_names:
            issues.append(f"Duplicate WAF rule name '{name}' in manifest.")
        seen_waf_names.add(name)
        if not expr.strip():
            issues.append(f"WAF rule '{name}' has empty expression.")
        if expr.count("(") != expr.count(")"):
            issues.append(f"WAF rule '{name}' has unbalanced parentheses.")
        for paid in PAID_ONLY_EXPR_MARKERS:
            if paid in expr:
                issues.append(f"WAF rule '{name}' uses paid-tier field '{paid}'.")
        if rule.get("action") == "managed_challenge" and "/api/admin" in expr:
            issues.append(f"WAF rule '{name}' must not apply managed_challenge to /api/admin.")

    rl_info = config.get("rate_limiting_assessment", {})
    if rl_info.get("cloudflare_free_rule_applied"):
        issues.append("Free rate limit rule must remain disabled for Stage A.")

    seen_cache_names: set[str] = set()
    for idx, rule in enumerate(config.get("cache_rules", [])):
        expr = str(rule.get("expression", ""))
        name = str(rule.get("name", f"cache-{idx}"))
        if name in seen_cache_names:
            issues.append(f"Duplicate Cache rule name '{name}' in manifest.")
        seen_cache_names.add(name)
        if not expr.strip() or expr.count("(") != expr.count(")"):
            issues.append("Invalid cache rule expression syntax.")
        if rule.get("action") != "set_cache_settings" or rule.get("action_parameters", {}).get("cache") is not False:
            issues.append("API cache rule must explicitly disable caching (cache=false).")

    return issues


def _sanitize_rule_for_put(rule: dict, override_id: str | None = None) -> dict:
    clean = {k: rule[k] for k in WRITABLE_RULE_FIELDS if k in rule and rule[k] is not None}
    if override_id:
        clean["id"] = override_id
    return clean


def _normalize_rule_for_compare(rule: dict) -> dict:
    return {
        "description": rule.get("description", ""),
        "expression": str(rule.get("expression", "")).strip(),
        "action": rule.get("action", ""),
        "action_parameters": rule.get("action_parameters"),
        "enabled": bool(rule.get("enabled", True)),
    }


def _cf_request(method: str, path: str, token: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        f"{CF_API_BASE}{path}",
        data=data,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method=method,
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _get_live_phase_rules(zone_id: str, phase: str, token: str) -> list[dict]:
    try:
        current = _cf_request("GET", f"/zones/{zone_id}/rulesets/phases/{phase}/entrypoint", token)
        return list((current.get("result") or {}).get("rules") or [])
    except urllib.error.HTTPError as err:
        if err.code == 404:
            return []
        raise


def _get_live_settings(zone_id: str, token: str) -> dict[str, object]:
    resp = _cf_request("GET", f"/zones/{zone_id}/settings", token)
    return {item.get("id"): item.get("value") for item in (resp.get("result") or []) if item.get("id")}


def _resolve_stages(stage: str) -> list[str]:
    if stage == "all":
        return ["A1a", "A1b", "A2", "A3", "A4", "A5"]
    parts = [p.strip() for p in stage.split(",") if p.strip()]
    ordered_valid = ("A1a", "A1b", "A2", "A3", "A4", "A5")
    if not parts or any(p not in ordered_valid for p in parts):
        raise ValueError(f"Unsupported stage: {stage}")
    return list(dict.fromkeys(parts))


def _target_rule_for_stage(stage: str, config: dict) -> dict | None:
    if stage in STAGE_WAF_RULE_NAME:
        target_name = STAGE_WAF_RULE_NAME[stage]
        return next((r for r in config.get("waf_custom_rules", []) if r.get("name") == target_name), None)
    if stage in STAGE_CACHE_RULE_NAME:
        target_name = STAGE_CACHE_RULE_NAME[stage]
        return next((r for r in config.get("cache_rules", []) if r.get("name") == target_name), None)
    return None


def _normalized_target_rule(rule_def: dict) -> dict:
    return _normalize_rule_for_compare({
        "description": rule_def["name"],
        "expression": rule_def["expression"],
        "action": rule_def["action"],
        **({"action_parameters": rule_def["action_parameters"]} if "action_parameters" in rule_def else {}),
        "enabled": bool(rule_def.get("enabled", True)),
    })


def get_stage_status(
    stage: str,
    config: dict,
    live_settings: dict[str, object],
    live_waf: list[dict],
    live_cache: list[dict],
) -> str:
    """Return 'APPLIED' iff live Cloudflare configuration already matches the target manifest for stage."""
    if stage in STAGE_SETTINGS:
        rec = config.get("recommended_zone_settings", {})
        return "APPLIED" if all(live_settings.get(sid) == rec.get(sid) for sid in STAGE_SETTINGS[stage]) else "PENDING"

    rule_def = _target_rule_for_stage(stage, config)
    if rule_def is None:
        return "PENDING"
    target_name = rule_def["name"]
    phase_rules = live_waf if stage in STAGE_WAF_RULE_NAME else live_cache
    matches = [_normalize_rule_for_compare(r) for r in phase_rules if r.get("description") == target_name]
    if len(matches) > 1:
        raise DriftDetectedError(f"Duplicate live rules found for '{target_name}' during stage {stage} inspection.")
    return "APPLIED" if len(matches) == 1 and matches[0] == _normalized_target_rule(rule_def) else "PENDING"


def inspect_stages(
    config: dict,
    live_settings: dict[str, object],
    live_waf: list[dict],
    live_cache: list[dict],
    stages: list[str] | None = None,
) -> dict:
    """Inspect stage alignment ('APPLIED' vs 'PENDING') without mutating Cloudflare."""
    target_stages = stages or ["A1a", "A1b", "A2", "A3", "A4", "A5"]
    statuses = {st: get_stage_status(st, config, live_settings, live_waf, live_cache) for st in target_stages}
    return {
        "stages": statuses,
        "applied": [st for st, val in statuses.items() if val == "APPLIED"],
        "pending": [st for st, val in statuses.items() if val == "PENDING"],
    }


def extract_snapshot_components(snap: dict) -> tuple[dict, list[dict], list[dict]]:
    """Extract settings, WAF rules, and cache rules safely from a Cloudflare audit snapshot."""
    cf_snap = snap.get("cloudflare_api") or {}
    snap_settings = cf_snap.get("settings") or {}
    rulesets = cf_snap.get("rulesets") or {}
    snap_waf = (rulesets.get("http_request_firewall_custom") or {}).get("result", {}).get("rules") or []
    cache_phase = rulesets.get("http_request_cache_settings") or {}
    snap_cache = ((cache_phase.get("result") or {}).get("rules") or []) if "result" in cache_phase else []
    return snap_settings, snap_waf, snap_cache


def is_snapshot_verified(snap_path: Path) -> bool:
    """Return True iff snap_path exists and holds a verified authenticated Cloudflare snapshot."""
    if not snap_path.is_file():
        return False
    try:
        data = json.loads(snap_path.read_text(encoding="utf-8"))
        cf = data.get("cloudflare_api") or {}
        tv = cf.get("token_verification") or {}
        return bool(cf.get("available") and tv.get("verified"))
    except Exception:
        return False


def verify_snapshot_state(snap: dict, config: dict, require_post_batch1: bool = False) -> tuple[bool, dict]:
    """Verify baseline or post-Batch-1 safety constraints in an authenticated Cloudflare snapshot."""
    cf = snap.get("cloudflare_api") or {}
    tv = cf.get("token_verification") or {}
    z = cf.get("zone") or {}
    s, snap_waf, snap_cache = extract_snapshot_components(snap)
    hsts = (s.get("security_header") or {}).get("strict_transport_security") or {}

    stage_summary: dict
    try:
        stage_summary = inspect_stages(config, s, snap_waf, snap_cache, stages=["A1a", "A1b", "A2", "A3", "A4", "A5"])
    except DriftDetectedError as exc:
        stage_summary = {"error": str(exc), "pending": ["DUPLICATE_OR_DRIFT"]}

    base_ok = bool(
        cf.get("available")
        and tv.get("verified")
        and z.get("name") == "biconnect.click"
        and s.get("always_use_https") == "on"
        and s.get("ssl") == "full"
        and not bool(hsts.get("enabled"))
    )
    post_ok = True
    if require_post_batch1:
        post_ok = bool(s.get("min_tls_version") == "1.2" and not stage_summary.get("pending") and "error" not in stage_summary)

    ok = base_ok and post_ok
    detail = {
        "ok": ok,
        "token_format_warnings": cf.get("token_format_warnings"),
        "token_verified": bool(tv.get("verified")),
        "zone": z.get("name"),
        "zone_error": cf.get("zone_error"),
        "settings_error": cf.get("settings_error"),
        "always_use_https": s.get("always_use_https"),
        "min_tls_version": s.get("min_tls_version"),
        "ssl": s.get("ssl"),
        "hsts_enabled": bool(hsts.get("enabled")),
        "stage_summary": stage_summary,
    }
    return ok, detail


def _check_drift_before_apply(
    zone_id: str,
    token: str,
    snap: dict,
    stages: list[str],
    live_settings: dict[str, object] | None = None,
    live_waf: list[dict] | None = None,
    live_cache: list[dict] | None = None,
    config: dict | None = None,
) -> tuple[dict[str, object], list[dict], list[dict]]:
    cf_snap = snap.get("cloudflare_api") or {}
    if not cf_snap.get("available"):
        raise DriftDetectedError("Snapshot does not contain authenticated cloudflare_api data.")
    snap_zone = str(cf_snap.get("zone_id") or "").strip()
    if snap_zone and snap_zone != zone_id:
        raise DriftDetectedError(f"Snapshot zone_id '{snap_zone}' does not match CLOUDFLARE_ZONE_ID '{zone_id}'.")

    snap_settings = cf_snap.get("settings") or {}
    rec_settings = (config or {}).get("recommended_zone_settings") or {}
    need_settings = any(s in STAGE_SETTINGS for s in stages)
    if live_settings is None:
        live_settings = _get_live_settings(zone_id, token) if need_settings else {}
    for stage in stages:
        for sid in STAGE_SETTINGS.get(stage, ()):
            if sid not in snap_settings:
                raise DriftDetectedError(f"Snapshot is missing baseline value for setting '{sid}'.")
            live_val = live_settings.get(sid)
            snap_val = snap_settings.get(sid)
            if live_val != snap_val and not (config and sid in rec_settings and live_val == rec_settings.get(sid)):
                raise DriftDetectedError(
                    f"Drift detected on setting '{sid}': live={live_val!r} != snapshot={snap_val!r}."
                )

    need_waf = any(s in STAGE_WAF_RULE_NAME for s in stages)
    if live_waf is None:
        live_waf = _get_live_phase_rules(zone_id, "http_request_firewall_custom", token) if need_waf else []
    if need_waf:
        snap_waf = ((cf_snap.get("rulesets") or {}).get("http_request_firewall_custom") or {}).get("result", {}).get("rules") or []
        snap_non_bi = [_normalize_rule_for_compare(r) for r in snap_waf if not str(r.get("description", "")).startswith("BiConnect - ")]
        live_non_bi = [_normalize_rule_for_compare(r) for r in live_waf if not str(r.get("description", "")).startswith("BiConnect - ")]
        if live_non_bi != snap_non_bi:
            raise DriftDetectedError("Non-BiConnect WAF rules changed since snapshot; refusing to mutate ruleset.")
        for stage in stages:
            if stage in STAGE_WAF_RULE_NAME:
                target_name = STAGE_WAF_RULE_NAME[stage]
                snap_matches = [_normalize_rule_for_compare(r) for r in snap_waf if r.get("description") == target_name]
                live_matches = [_normalize_rule_for_compare(r) for r in live_waf if r.get("description") == target_name]
                if len(live_matches) > 1:
                    raise DriftDetectedError(f"Duplicate live WAF rules found for '{target_name}'. Resolve manually before applying.")
                rule_def = _target_rule_for_stage(stage, config) if config else None
                already_target = bool(rule_def and len(live_matches) == 1 and live_matches[0] == _normalized_target_rule(rule_def))
                if live_matches != snap_matches and not already_target:
                    raise DriftDetectedError(
                        f"WAF rule '{target_name}' drifted from snapshot before applying stage {stage}."
                    )

    need_cache = any(s in STAGE_CACHE_RULE_NAME for s in stages)
    if live_cache is None:
        live_cache = _get_live_phase_rules(zone_id, "http_request_cache_settings", token) if need_cache else []
    if need_cache:
        cache_phase = (cf_snap.get("rulesets") or {}).get("http_request_cache_settings") or {}
        snap_cache = ((cache_phase.get("result") or {}).get("rules") or []) if "result" in cache_phase else []
        snap_non_bi_c = [_normalize_rule_for_compare(r) for r in snap_cache if not str(r.get("description", "")).startswith("BiConnect - ")]
        live_non_bi_c = [_normalize_rule_for_compare(r) for r in live_cache if not str(r.get("description", "")).startswith("BiConnect - ")]
        if live_non_bi_c != snap_non_bi_c:
            raise DriftDetectedError("Non-BiConnect Cache rules changed since snapshot; refusing to mutate cache ruleset.")
        for stage in stages:
            if stage in STAGE_CACHE_RULE_NAME:
                target_name = STAGE_CACHE_RULE_NAME[stage]
                snap_matches = [_normalize_rule_for_compare(r) for r in snap_cache if r.get("description") == target_name]
                live_matches = [_normalize_rule_for_compare(r) for r in live_cache if r.get("description") == target_name]
                if len(live_matches) > 1:
                    raise DriftDetectedError(f"Duplicate live Cache rules found for '{target_name}'. Resolve manually before applying.")
                rule_def = _target_rule_for_stage(stage, config) if config else None
                already_target = bool(rule_def and len(live_matches) == 1 and live_matches[0] == _normalized_target_rule(rule_def))
                if live_matches != snap_matches and not already_target:
                    raise DriftDetectedError(
                        f"Cache rule '{target_name}' drifted from snapshot before applying stage {stage}."
                    )

    return live_settings, live_waf, live_cache


def _upsert_single_rule_in_place(existing_rules: list[dict], rule_def: dict, max_total_rules: int | None = None) -> list[dict]:
    target_name = rule_def["name"]
    new_rule_payload = {
        "description": target_name,
        "expression": rule_def["expression"],
        "action": rule_def["action"],
        **({"action_parameters": rule_def["action_parameters"]} if "action_parameters" in rule_def else {}),
        "enabled": bool(rule_def.get("enabled", True)),
    }
    desired: list[dict] = []
    replaced = False
    for ex in existing_rules:
        if ex.get("description") == target_name:
            if not replaced:
                desired.append(_sanitize_rule_for_put(new_rule_payload, override_id=ex.get("id")))
                replaced = True
        else:
            desired.append(_sanitize_rule_for_put(ex))
    if not replaced:
        desired.append(_sanitize_rule_for_put(new_rule_payload))
    if max_total_rules is not None and len(desired) > max_total_rules:
        raise DriftDetectedError(
            f"Rule count {len(desired)} would exceed Free limit ({max_total_rules}) when preserving existing rules."
        )
    return desired


def _apply_stage(
    stage: str,
    zone_id: str,
    token: str,
    config: dict,
    live_waf: list[dict],
    live_cache: list[dict],
) -> tuple[list[dict], list[dict]]:
    if stage in STAGE_SETTINGS:
        rec = config.get("recommended_zone_settings", {})
        for sid in STAGE_SETTINGS[stage]:
            _cf_request("PATCH", f"/zones/{zone_id}/settings/{sid}", token, {"value": rec[sid]})
        return live_waf, live_cache

    if stage in STAGE_WAF_RULE_NAME:
        target_name = STAGE_WAF_RULE_NAME[stage]
        rule_def = next(r for r in config.get("waf_custom_rules", []) if r["name"] == target_name)
        desired = _upsert_single_rule_in_place(live_waf, rule_def, max_total_rules=5)
        resp = _cf_request("PUT", f"/zones/{zone_id}/rulesets/phases/http_request_firewall_custom/entrypoint", token, {"rules": desired})
        updated = list((resp.get("result") or {}).get("rules") or desired)
        return updated, live_cache

    if stage in STAGE_CACHE_RULE_NAME:
        target_name = STAGE_CACHE_RULE_NAME[stage]
        rule_def = next(r for r in config.get("cache_rules", []) if r["name"] == target_name)
        desired = _upsert_single_rule_in_place(live_cache, rule_def)
        resp = _cf_request("PUT", f"/zones/{zone_id}/rulesets/phases/http_request_cache_settings/entrypoint", token, {"rules": desired})
        updated = list((resp.get("result") or {}).get("rules") or desired)
        return live_waf, updated

    return live_waf, live_cache


def _rollback_stages(stages: list[str], zone_id: str, token: str, snap: dict) -> None:
    cf = snap.get("cloudflare_api", {})
    snap_settings = cf.get("settings") or {}
    live_settings = _get_live_settings(zone_id, token)

    target_setting_ids: list[str] = []
    for st in stages:
        target_setting_ids.extend(STAGE_SETTINGS.get(st, ()))
    for sid in dict.fromkeys(target_setting_ids):
        if sid in snap_settings and live_settings.get(sid) != snap_settings[sid]:
            _cf_request("PATCH", f"/zones/{zone_id}/settings/{sid}", token, {"value": snap_settings[sid]})

    if len(stages) == 6:
        for phase in ("http_request_firewall_custom", "http_request_cache_settings"):
            phase_data = (cf.get("rulesets") or {}).get(phase) or {}
            rules = (phase_data.get("result") or {}).get("rules")
            if isinstance(rules, list):
                sanitized = [_sanitize_rule_for_put(r) for r in rules]
                _cf_request("PUT", f"/zones/{zone_id}/rulesets/phases/{phase}/entrypoint", token, {"rules": sanitized})
            elif phase_data.get("http_error") == 404:
                try:
                    _cf_request("PUT", f"/zones/{zone_id}/rulesets/phases/{phase}/entrypoint", token, {"rules": []})
                except urllib.error.HTTPError as err:
                    if err.code != 404:
                        raise
        return

    waf_targets = [STAGE_WAF_RULE_NAME[s] for s in stages if s in STAGE_WAF_RULE_NAME]
    if waf_targets:
        snap_waf = ((cf.get("rulesets") or {}).get("http_request_firewall_custom") or {}).get("result", {}).get("rules") or []
        snap_by_name = {r.get("description"): r for r in snap_waf}
        live_waf = _get_live_phase_rules(zone_id, "http_request_firewall_custom", token)
        desired_waf: list[dict] = []
        seen_names: set[str] = set()
        for lr in live_waf:
            desc = lr.get("description")
            if desc in waf_targets:
                if desc not in seen_names and desc in snap_by_name:
                    desired_waf.append(_sanitize_rule_for_put(snap_by_name[desc]))
                    seen_names.add(desc)
            else:
                desired_waf.append(_sanitize_rule_for_put(lr))
        for t in waf_targets:
            if t not in seen_names and t in snap_by_name:
                desired_waf.append(_sanitize_rule_for_put(snap_by_name[t]))
        _cf_request("PUT", f"/zones/{zone_id}/rulesets/phases/http_request_firewall_custom/entrypoint", token, {"rules": desired_waf})

    cache_targets = [STAGE_CACHE_RULE_NAME[s] for s in stages if s in STAGE_CACHE_RULE_NAME]
    if cache_targets:
        cache_phase = (cf.get("rulesets") or {}).get("http_request_cache_settings") or {}
        snap_cache = ((cache_phase.get("result") or {}).get("rules") or []) if "result" in cache_phase else []
        snap_by_name_c = {r.get("description"): r for r in snap_cache}
        live_cache = _get_live_phase_rules(zone_id, "http_request_cache_settings", token)
        desired_cache: list[dict] = []
        for lr in live_cache:
            desc = lr.get("description")
            if desc in cache_targets:
                if desc in snap_by_name_c:
                    desired_cache.append(_sanitize_rule_for_put(snap_by_name_c[desc]))
            else:
                desired_cache.append(_sanitize_rule_for_put(lr))
        try:
            _cf_request("PUT", f"/zones/{zone_id}/rulesets/phases/http_request_cache_settings/entrypoint", token, {"rules": desired_cache})
        except urllib.error.HTTPError as err:
            if err.code != 404:
                raise


def main() -> int:
    parser = argparse.ArgumentParser(description="BiConnect Cloudflare Free validator, dry-run, staged apply, and rollback")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--stage", default="all", help="Select Stage A step (A1a..A5), comma-separated list (e.g. A3,A4,A5), or 'all'")
    parser.add_argument("--inspect", action="store_true", help="Inspect stage alignment (APPLIED vs PENDING) using --snapshot or live API")
    parser.add_argument("--is-snapshot-verified", default="", help="Exit 0 and print YES iff the given snapshot file has verified Cloudflare API data")
    parser.add_argument("--verify-snapshot", default="", help="Verify pre-apply snapshot baseline safety (token, zone, A1a on, HSTS off, SSL full)")
    parser.add_argument("--verify-post-batch1", default="", help="Verify post-Batch-1 snapshot has all A1a..A5 APPLIED and safe settings")
    parser.add_argument("--apply", action="store_true", help="Apply changes to Cloudflare API (requires confirmation + snapshot)")
    parser.add_argument("--confirm-production-mutation", action="store_true")
    parser.add_argument("--snapshot", default="", help="Path to pre-change snapshot JSON produced by cf_audit_snapshot.py")
    parser.add_argument("--rollback", default="", help="Restore zone settings & phase rulesets from snapshot JSON")
    args = parser.parse_args()

    if args.is_snapshot_verified:
        verified = is_snapshot_verified(Path(args.is_snapshot_verified))
        print("YES" if verified else "NO")
        return 0 if verified else 1

    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    issues = validate_manifest(config)
    if issues:
        print("VALIDATION FAILED:")
        for issue in issues:
            print(f"  - {issue}")
        return 1

    if args.verify_snapshot or args.verify_post_batch1:
        target_path = Path(args.verify_post_batch1 or args.verify_snapshot)
        if not target_path.is_file():
            print(json.dumps({"ok": False, "error": f"Snapshot not found: {target_path}"}))
            return 2
        snap = json.loads(target_path.read_text(encoding="utf-8"))
        ok, detail = verify_snapshot_state(snap, config, require_post_batch1=bool(args.verify_post_batch1))
        print(json.dumps(detail, indent=2))
        return 0 if ok else 2

    try:
        stages = _resolve_stages(args.stage)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.inspect:
        if args.snapshot:
            if not Path(args.snapshot).is_file():
                print(f"ERROR: Snapshot not found: {args.snapshot}", file=sys.stderr)
                return 2
            snap = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
            cf_snap = snap.get("cloudflare_api") or {}
            if not cf_snap.get("available"):
                print("ERROR: Snapshot does not contain authenticated cloudflare_api data.", file=sys.stderr)
                return 2
            snap_settings, snap_waf, snap_cache = extract_snapshot_components(snap)
            print(json.dumps(inspect_stages(config, snap_settings, snap_waf, snap_cache, stages=stages), indent=2))
            return 0

        token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
        zone_id = os.getenv("CLOUDFLARE_ZONE_ID", "").strip()
        if not token or not zone_id:
            print("BLOCKED: Pass --snapshot or configure CLOUDFLARE_API_TOKEN and CLOUDFLARE_ZONE_ID for live --inspect.", file=sys.stderr)
            return 2
        live_settings = _get_live_settings(zone_id, token)
        live_waf = _get_live_phase_rules(zone_id, "http_request_firewall_custom", token)
        live_cache = _get_live_phase_rules(zone_id, "http_request_cache_settings", token)
        print(json.dumps(inspect_stages(config, live_settings, live_waf, live_cache, stages=stages), indent=2))
        return 0

    print(f"LOCAL MANIFEST VALIDATION PASSED ({len(config.get('waf_custom_rules', []))} WAF rules, {len(config.get('cache_rules', []))} cache rule).")

    if args.rollback:
        if not args.confirm_production_mutation:
            print("ERROR: --rollback modifies Cloudflare production config and requires --confirm-production-mutation.", file=sys.stderr)
            return 2
        token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
        zone_id = os.getenv("CLOUDFLARE_ZONE_ID", "").strip()
        if not token or not zone_id:
            print("ERROR: CLOUDFLARE_API_TOKEN and CLOUDFLARE_ZONE_ID are required.", file=sys.stderr)
            return 2
        snap = json.loads(Path(args.rollback).read_text(encoding="utf-8"))
        try:
            _rollback_stages(stages, zone_id, token, snap)
        except urllib.error.HTTPError as err:
            if err.code in (401, 403):
                print(
                    f"PERMISSION DENIED (HTTP {err.code}): Edit token required (Zone Settings:Edit, Zone WAF:Edit, Cache Rules:Edit). Do NOT use read-only audit tokens for rollback.",
                    file=sys.stderr,
                )
                return 4
            raise
        print(f"ROLLBACK COMPLETE for stage(s) {stages} from snapshot.")
        return 0

    if not args.apply:
        print(f"DRY-RUN ONLY (stage={args.stage}): No Cloudflare API changes performed.")
        return 0

    if not args.confirm_production_mutation or not args.snapshot or not Path(args.snapshot).is_file():
        print(
            "BLOCKED: --apply requires explicit --confirm-production-mutation AND an existing --snapshot file.",
            file=sys.stderr,
        )
        return 2

    token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    zone_id = os.getenv("CLOUDFLARE_ZONE_ID", "").strip()
    if not token or not zone_id:
        print("BLOCKED: CLOUDFLARE_API_TOKEN and CLOUDFLARE_ZONE_ID must be set to apply changes via API.", file=sys.stderr)
        return 2

    snap = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    try:
        live_settings, live_waf, live_cache = _check_drift_before_apply(zone_id, token, snap, stages, config=config)
        for st in stages:
            if get_stage_status(st, config, live_settings, live_waf, live_cache) == "APPLIED":
                print(f"SKIPPED STAGE {st}: ALREADY_APPLIED (matches manifest; no mutation performed).")
                continue
            live_waf, live_cache = _apply_stage(st, zone_id, token, config, live_waf, live_cache)
            print(f"APPLIED STAGE {st} SUCCESSFULLY.")
    except DriftDetectedError as exc:
        print(f"ABORTED DUE TO DRIFT OR QUOTA GUARD: {exc}", file=sys.stderr)
        return 3
    except urllib.error.HTTPError as err:
        if err.code in (401, 403):
            print(
                f"PERMISSION DENIED (HTTP {err.code}): Mutating Stage A requires Edit permissions (Zone Settings:Edit, Zone WAF:Edit, Cache Rules:Edit), NOT a Read-only audit token.",
                file=sys.stderr,
            )
            return 4
        raw = ""
        try:
            raw = err.read(2048).decode("utf-8", errors="replace")
        except Exception:
            pass
        print(f"CLOUDFLARE API ERROR (HTTP {err.code}): {raw}", file=sys.stderr)
        return 5
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
