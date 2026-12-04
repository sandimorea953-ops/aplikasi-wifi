"""Non-destructive per-stage smoke tests for BiConnect Cloudflare Stage A1a..A5 deployment."""

from __future__ import annotations

import argparse
import http.client
import json
import ssl
import sys
import time
import urllib.error
import urllib.request
import warnings

VALID_STAGES = ("A1a", "A1b", "A2", "A3", "A4", "A5", "baseline", "all")
PROPAGATING_STAGES = ("A1b", "A2", "A3", "A4", "A5")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _http_probe(method: str, url: str, body: bytes | None = None, headers: dict[str, str] | None = None) -> dict:
    opener = urllib.request.build_opener(_NoRedirect)
    req_headers = {"User-Agent": "BiConnect-StageSmoke/1.0", **(headers or {})}
    req = urllib.request.Request(url, data=body, headers=req_headers, method=method)
    try:
        resp = opener.open(req, timeout=10)
        return {"method": method, "url": url, "status": resp.status, "headers": {k.lower(): v for k, v in resp.headers.items()}}
    except urllib.error.HTTPError as err:
        return {"method": method, "url": url, "status": err.code, "headers": {k.lower(): v for k, v in err.headers.items()}}
    except Exception as exc:
        return {"method": method, "url": url, "status": None, "headers": {}, "error": type(exc).__name__}


def _check_tls_min_version(host: str) -> dict:
    supported: list[str] = []
    rejected_legacy: list[str] = []
    for label, ver in (("TLSv1.2", ssl.TLSVersion.TLSv1_2), ("TLSv1.3", ssl.TLSVersion.TLSv1_3)):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.load_default_certs()
        ctx.minimum_version = ver
        ctx.maximum_version = ver
        try:
            with ctx.wrap_socket(http.client.socket.create_connection((host, 443), timeout=5), server_hostname=host) as sock:
                supported.append(sock.version() or label)
        except Exception:
            pass
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        for label, ver in (("TLSv1.0", ssl.TLSVersion.TLSv1), ("TLSv1.1", ssl.TLSVersion.TLSv1_1)):
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            ctx.load_default_certs()
            # Drop OpenSSL client @SECLEVEL=2 so legacy TLS 1.0/1.1 actually hits Cloudflare's edge policy instead of failing client-side.
            ctx.set_ciphers("ALL:@SECLEVEL=0")
            try:
                ctx.minimum_version = ver
                ctx.maximum_version = ver
                with ctx.wrap_socket(http.client.socket.create_connection((host, 443), timeout=5), server_hostname=host):
                    pass
            except Exception:
                rejected_legacy.append(label)
    return {"host": host, "supported_modern": supported, "rejected_legacy": rejected_legacy}


def run_stage_smoke(stage: str) -> list[dict]:
    results: list[dict] = []

    if stage in ("baseline", "all"):
        checks = [
            ("GET", "https://api.biconnect.click/health", None, {}, lambda r: r["status"] == 200 and "strict-transport-security" not in r["headers"], "API health 200, HSTS absent"),
            ("GET", "https://api.biconnect.click/packages", None, {}, lambda r: r["status"] == 200, "Catalog packages 200"),
            ("POST", "https://api.biconnect.click/orders", b"{}", {"Content-Type": "application/json"}, lambda r: r["status"] == 503, "STOP_SALE enforced (503)"),
            ("POST", "https://api.biconnect.click/webhooks/api-co-id/native", b"{}", {"Content-Type": "application/json"}, lambda r: r["status"] == 403, "WhatsApp HMAC guard intact (403)"),
            ("POST", "https://api.biconnect.click/api/v1/payments/doku/notify", b"{}", {"Content-Type": "application/json"}, lambda r: r["status"] == 503, "DOKU unconfigured fail-closed intact (503)"),
            ("GET", "https://admin.biconnect.click/", None, {}, lambda r: r["status"] == 302 and "cloudflareaccess.com" in r["headers"].get("location", ""), "Admin Zero Trust Access intact (302)"),
            ("GET", "https://biconnect.click/", None, {}, lambda r: r["status"] == 200 and "strict-transport-security" not in r["headers"], "Main web 200, HSTS absent"),
        ]
        for m, u, b, h, pred, desc in checks:
            r = _http_probe(m, u, b, h)
            results.append({"stage": "baseline", "check": desc, "url": u, "status": r["status"], "passed": bool(pred(r))})

    if stage in ("A1a", "all"):
        r = _http_probe("GET", "http://api.biconnect.click/health")
        ok = r["status"] == 301 and r["headers"].get("location", "").startswith("https://api.biconnect.click/")
        results.append({"stage": "A1a", "check": "HTTP->HTTPS redirect on api.biconnect.click", "url": r["url"], "status": r["status"], "passed": ok})

    if stage in ("A1b", "all"):
        for host in ("biconnect.click", "api.biconnect.click", "admin.biconnect.click"):
            tls_res = _check_tls_min_version(host)
            ok = "TLSv1.2" in tls_res["supported_modern"] and "TLSv1.0" in tls_res["rejected_legacy"] and "TLSv1.1" in tls_res["rejected_legacy"]
            results.append({"stage": "A1b", "check": f"TLS 1.2+ allowed & 1.0/1.1 rejected on {host}", "url": f"https://{host}/", "status": tls_res, "passed": ok})

    if stage in ("A2", "all"):
        for u in ("https://api.biconnect.click/.ENV", "https://api.biconnect.click/.git/config", "https://admin.biconnect.click/.env", "https://admin.biconnect.click/.git/config"):
            r = _http_probe("GET", u)
            results.append({"stage": "A2", "check": "Case-insensitive sensitive file block on api & admin", "url": u, "status": r["status"], "passed": r["status"] == 403})

    if stage in ("A3", "all"):
        for u in ("https://api.biconnect.click/health", "https://admin.biconnect.click/"):
            for m in ("TRACE", "TRACK"):
                r = _http_probe(m, u)
                results.append({"stage": "A3", "check": f"{m} rejected at edge", "url": u, "status": r["status"], "passed": r["status"] in (403, 405)})

    if stage in ("A4", "all"):
        for u in ("https://api.biconnect.click/admin/me", "https://api.biconnect.click/docs", "https://api.biconnect.click/openapi.json", "https://api.biconnect.click/ready", "https://api.biconnect.click/doku/mock/notifications"):
            r = _http_probe("GET", u)
            results.append({"stage": "A4", "check": "Restricted path blocked at Cloudflare WAF (403)", "url": u, "status": r["status"], "passed": r["status"] == 403})

    if stage in ("A5", "all"):
        for u in ("https://api.biconnect.click/health", "https://api.biconnect.click/packages"):
            r = _http_probe("GET", u)
            cf_cache = r["headers"].get("cf-cache-status", "")
            ok = r["status"] == 200 and cf_cache != "HIT"
            results.append({
                "stage": "A5",
                "check": f"Cache bypass / non-cached API ({cf_cache})",
                "url": u,
                "status": r["status"],
                "cf_cache_status": cf_cache,
                "passed": ok,
            })

    return results


def run_stage_smoke_with_propagation(stage: str, propagate_wait: int = 0) -> list[dict]:
    """Run smoke checks, retrying propagation-sensitive Cloudflare edge stages up to propagate_wait seconds."""
    out = run_stage_smoke(stage)
    if propagate_wait <= 0 or stage not in (*PROPAGATING_STAGES, "all"):
        return out
    deadline = time.monotonic() + propagate_wait
    while any(not item["passed"] and item["stage"] in PROPAGATING_STAGES for item in out):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(4.0, remaining))
        out = run_stage_smoke(stage)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Non-destructive smoke tests for Cloudflare Stage A deployment")
    parser.add_argument("--stage", default="baseline", choices=VALID_STAGES)
    parser.add_argument(
        "--propagate-wait",
        type=int,
        default=0,
        help="Optional seconds to poll for Cloudflare edge ruleset/TLS propagation after mutation",
    )
    args = parser.parse_args()
    out = run_stage_smoke_with_propagation(args.stage, propagate_wait=max(0, args.propagate_wait))
    print(json.dumps(out, indent=2))
    failed = [item for item in out if not item["passed"]]
    if failed:
        print(f"SMOKE TEST FAILED: {len(failed)}/{len(out)} checks did not meet post-{args.stage} target.", file=sys.stderr)
        return 1
    print(f"SMOKE TEST PASSED: {len(out)}/{len(out)} checks ok for stage={args.stage}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
