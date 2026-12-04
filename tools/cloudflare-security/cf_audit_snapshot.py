"""Read-only Cloudflare Free & public edge security audit + snapshot tool for BiConnect.

Usage:
  python tools/cloudflare-security/cf_audit_snapshot.py [--out-dir <path>]

Behavior:
- Always runs non-destructive public DNS, TLS protocol/certificate, and single-probe
  HTTPS header/security checks against biconnect.click, api.biconnect.click, and admin.biconnect.click.
- If CLOUDFLARE_API_TOKEN and CLOUDFLARE_ZONE_ID exist in environment variables, performs
  READ-ONLY Cloudflare REST API v4 calls to snapshot DNS, SSL/TLS settings, rulesets,
  and Access/tunnel status without ever printing or persisting secrets.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import socket
import ssl
import sys
import urllib.error
import urllib.request

DOMAINS = ("biconnect.click", "api.biconnect.click", "admin.biconnect.click")
CF_API_BASE = "https://api.cloudflare.com/client/v4"
PHASES = (
    "http_request_firewall_custom",
    "http_ratelimit",
    "http_request_cache_settings",
    "http_request_firewall_managed",
)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _probe_tls(host: str) -> dict:
    supported: list[str] = []
    cert_summary: dict = {}
    for label, ver in (("TLSv1.2", ssl.TLSVersion.TLSv1_2), ("TLSv1.3", ssl.TLSVersion.TLSv1_3)):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.load_default_certs()
        ctx.minimum_version = ver
        ctx.maximum_version = ver
        try:
            with ctx.wrap_socket(socket.create_connection((host, 443), timeout=5), server_hostname=host) as sock:
                supported.append(sock.version() or label)
                if not cert_summary:
                    cert = sock.getpeercert() or {}
                    cert_summary = {
                        "issuer": dict(x[0] for x in cert.get("issuer", ())),
                        "notAfter": cert.get("notAfter"),
                        "subjectAltName": [v for _, v in cert.get("subjectAltName", ())],
                    }
        except Exception:
            pass
    return {"protocols": supported, "certificate": cert_summary}


def _probe_http(method: str, url: str, body: bytes | None = None, headers: dict[str, str] | None = None) -> dict:
    opener = urllib.request.build_opener(_NoRedirect)
    req_headers = {"User-Agent": "BiConnect-CFAudit/1.0", **(headers or {})}
    req = urllib.request.Request(url, data=body, headers=req_headers, method=method)
    keep_headers = (
        "cache-control",
        "cf-cache-status",
        "strict-transport-security",
        "x-content-type-options",
        "x-frame-options",
        "server",
        "location",
        "cf-mitigated",
        "referrer-policy",
    )
    try:
        resp = opener.open(req, timeout=8)
        status = resp.status
        resp_hdrs = {k.lower(): v for k, v in resp.headers.items() if k.lower() in keep_headers}
    except urllib.error.HTTPError as err:
        status = err.code
        resp_hdrs = {k.lower(): v for k, v in err.headers.items() if k.lower() in keep_headers}
    except Exception as exc:
        return {"method": method, "url": url, "status": None, "error": type(exc).__name__}

    loc = resp_hdrs.get("location", "")
    if "cloudflareaccess.com" in loc:
        resp_hdrs["location"] = loc.split("?", 1)[0] + "?<REDACTED_ACCESS_META>"
    return {"method": method, "url": url, "status": status, "headers": resp_hdrs}


def _extract_cf_http_error(err: urllib.error.HTTPError) -> dict:
    """Extract only safe Cloudflare error codes/messages from HTTPError without echoing headers or secrets."""
    detail: dict = {"http_error": err.code}
    try:
        raw = err.read(2048)
        payload = json.loads(raw.decode("utf-8", errors="replace")) if raw else {}
        cf_errors = [
            {"code": item.get("code"), "message": item.get("message")}
            for item in (payload.get("errors") or [])[:5]
            if isinstance(item, dict)
        ]
        if cf_errors:
            detail["cf_errors"] = cf_errors
    except Exception:
        pass
    return detail


def _diagnose_token_hygiene(token: str) -> list[str]:
    """Return zero-secret format warning labels for common token copy/paste mistakes."""
    warnings: list[str] = []
    if any(ch.isspace() for ch in token):
        warnings.append("contains_whitespace")
    if token.lower().startswith("bearer "):
        warnings.append("has_bearer_prefix")
    if (len(token) >= 2 and token[0] == token[-1] and token[0] in {"'", '"'}) or '"' in token or "'" in token:
        warnings.append("has_quotes")
    if "<" in token or ">" in token:
        warnings.append("contains_angle_brackets")
    if token.lower() in {"token", "your_token", "cloudflare_api_token", "changeme", "..."}:
        warnings.append("looks_like_placeholder")
    return warnings


def _cf_api_get(path: str, token: str) -> dict:
    req = urllib.request.Request(
        f"{CF_API_BASE}{path}",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            return payload if payload.get("success") else {"error": payload.get("errors")}
    except urllib.error.HTTPError as err:
        return _extract_cf_http_error(err)
    except Exception as exc:
        return {"error": type(exc).__name__}


def _cf_api_graphql(query: str, variables: dict, token: str) -> dict:
    body = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(
        f"{CF_API_BASE}/graphql",
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return _extract_cf_http_error(err)
    except Exception as exc:
        return {"error": type(exc).__name__}


def _verify_token(zone_id: str, token: str, account_id: str | None = None) -> dict:
    """Verify Cloudflare bearer token using official User/Account endpoints without exposing secret values."""
    endpoints = ["/user/tokens/verify"]
    if account_id:
        endpoints.append(f"/accounts/{account_id}/tokens/verify")

    attempts: list[dict] = []
    for endpoint in endpoints:
        resp = _cf_api_get(endpoint, token)
        if resp and "result" in resp and isinstance(resp["result"], dict):
            res = resp["result"]
            return {
                "verified": res.get("status") == "active",
                "endpoint": endpoint,
                "status": res.get("status"),
                "not_before": res.get("not_before"),
                "expires_on": res.get("expires_on"),
            }
        attempts.append({"endpoint": endpoint, "response": resp})

    primary = attempts[0] if attempts else {"endpoint": "/user/tokens/verify", "response": {}}
    return {
        "verified": False,
        "endpoint": primary["endpoint"],
        "response": primary["response"],
        **({"attempts": attempts} if len(attempts) > 1 else {}),
    }


def _fetch_security_events(zone_id: str, token: str) -> dict:
    """Query read-only last-24h WAF/security event counts via Cloudflare GraphQL if token permits."""
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    query = """
    query BiConnectSecurityEvents($zoneTag: string!, $since: Time!) {
      viewer {
        zones(filter: {zoneTag: $zoneTag}) {
          firewallEventsAdaptiveGroups(limit: 25, filter: {datetime_geq: $since}) {
            count
            dimensions {
              action
              source
              clientRequestHTTPHost
            }
          }
        }
      }
    }
    """
    resp = _cf_api_graphql(query, {"zoneTag": zone_id, "since": since}, token)
    if "http_error" in resp or "error" in resp:
        return {"available": False, "detail": resp}
    errors = resp.get("errors")
    zones = ((resp.get("data") or {}).get("viewer") or {}).get("zones") or []
    if errors and not zones:
        return {"available": False, "errors": [e.get("message") for e in errors if isinstance(e, dict)]}
    groups = zones[0].get("firewallEventsAdaptiveGroups", []) if zones else []
    return {
        "available": True,
        "window_since_utc": since,
        "groups": groups,
        **({"partial_errors": [e.get("message") for e in errors if isinstance(e, dict)]} if errors else {}),
    }


def run_audit() -> dict:
    report: dict = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "domains": {},
        "public_probes": [],
        "cloudflare_api": {"available": False},
    }

    for host in DOMAINS:
        try:
            addrs = sorted({info[4][0] for info in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)})
        except OSError:
            addrs = []
        report["domains"][host] = {
            "resolved_ips": addrs,
            "tls": _probe_tls(host),
        }

    probes = [
        ("GET", "http://biconnect.click/", None, {}),
        ("GET", "https://biconnect.click/", None, {}),
        ("GET", "http://admin.biconnect.click/", None, {}),
        ("GET", "https://admin.biconnect.click/", None, {}),
        ("GET", "https://admin.biconnect.click/api/admin/me", None, {}),
        ("GET", "http://api.biconnect.click/health", None, {}),
        ("GET", "https://api.biconnect.click/health", None, {}),
        ("GET", "https://api.biconnect.click/packages", None, {}),
        ("GET", "https://api.biconnect.click/admin/me", None, {}),
        ("GET", "https://api.biconnect.click/docs", None, {}),
        ("GET", "https://api.biconnect.click/openapi.json", None, {}),
        ("GET", "https://api.biconnect.click/ready", None, {}),
        ("GET", "https://api.biconnect.click/.env", None, {}),
        ("TRACE", "https://api.biconnect.click/health", None, {}),
        ("POST", "https://api.biconnect.click/webhooks/api-co-id/native", b"{}", {"Content-Type": "application/json"}),
        ("POST", "https://api.biconnect.click/api/v1/payments/doku/notify", b"{}", {"Content-Type": "application/json"}),
    ]
    for method, url, body, hdrs in probes:
        report["public_probes"].append(_probe_http(method, url, body, hdrs))

    token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    zone_id = os.getenv("CLOUDFLARE_ZONE_ID", "").strip()
    if token and zone_id:
        hygiene = _diagnose_token_hygiene(token)
        zone_resp = _cf_api_get(f"/zones/{zone_id}", token)
        account_id = ((zone_resp.get("result") or {}).get("account") or {}).get("id") if isinstance(zone_resp, dict) else None
        cf_data: dict = {
            "available": True,
            "zone_id": zone_id,
            **({"token_format_warnings": hygiene} if hygiene else {}),
            "token_verification": _verify_token(zone_id, token, account_id=account_id),
            "rulesets": {},
        }
        if zone_resp and "result" in zone_resp:
            zr = zone_resp["result"]
            cf_data["zone"] = {
                "name": zr.get("name"),
                "status": zr.get("status"),
                "plan": (zr.get("plan") or {}).get("name"),
                "paused": zr.get("paused"),
            }
        else:
            cf_data["zone_error"] = zone_resp
        dns_resp = _cf_api_get(f"/zones/{zone_id}/dns_records?per_page=100", token)
        if dns_resp and "result" in dns_resp:
            cf_data["dns_records"] = [
                {
                    "id": rec.get("id"),
                    "type": rec.get("type"),
                    "name": rec.get("name"),
                    "content": rec.get("content"),
                    "proxied": rec.get("proxied"),
                    "ttl": rec.get("ttl"),
                }
                for rec in dns_resp["result"]
            ]
        else:
            cf_data["dns_records_error"] = dns_resp
        settings_resp = _cf_api_get(f"/zones/{zone_id}/settings", token)
        if settings_resp and "result" in settings_resp:
            wanted = {
                "ssl",
                "always_use_https",
                "min_tls_version",
                "tls_1_3",
                "automatic_https_rewrites",
                "security_level",
                "browser_check",
                "security_header",
            }
            cf_data["settings"] = {
                item.get("id"): item.get("value")
                for item in settings_resp["result"]
                if item.get("id") in wanted
            }
        else:
            cf_data["settings_error"] = settings_resp
        bot_resp = _cf_api_get(f"/zones/{zone_id}/bot_management", token)
        if bot_resp and "result" in bot_resp:
            cf_data["bot_management"] = {"available": True, "result": bot_resp["result"]}
        else:
            cf_data["bot_management"] = {"available": False, "detail": bot_resp}
        cf_data["security_events_24h"] = _fetch_security_events(zone_id, token)
        for phase in PHASES:
            cf_data["rulesets"][phase] = _cf_api_get(f"/zones/{zone_id}/rulesets/phases/{phase}/entrypoint", token)
        report["cloudflare_api"] = cf_data
    else:
        report["cloudflare_api"] = {
            "available": False,
            "reason": "CLOUDFLARE_API_TOKEN and/or CLOUDFLARE_ZONE_ID not configured in environment.",
        }
    return report


def _is_verified_snapshot(path: Path) -> bool:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        cf = data.get("cloudflare_api") or {}
        tv = cf.get("token_verification") or {}
        return bool(cf.get("available") and tv.get("verified"))
    except Exception:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="BiConnect Cloudflare read-only security audit & snapshot")
    parser.add_argument("--out", default="", help="Optional path to write JSON audit snapshot")
    parser.add_argument(
        "--protect-verified-snapshot",
        action="store_true",
        help="Refuse to overwrite --out if it already holds an authenticated verified snapshot",
    )
    args = parser.parse_args()

    if args.out and args.protect_verified_snapshot:
        out_path = Path(args.out)
        if out_path.is_file() and _is_verified_snapshot(out_path):
            print(f"PROTECTED: Verified snapshot already exists at {out_path}; refusing to overwrite.", file=sys.stderr)
            return 3

    audit = run_audit()
    text = json.dumps(audit, indent=2)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
        print(f"Snapshot written to {out_path}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
