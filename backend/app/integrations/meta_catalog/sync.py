"""BiConnect M33 — Read-Only Meta Discovery & Idempotent Non-Destructive Catalog Sync."""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
import json
from pathlib import Path
import re
import time
from typing import Any

import httpx

from app.core.config import Settings
from .policy import evaluate_meta_commerce_policy
from .specs import CANONICAL_BOT_NUMBER, MetaCatalogProductSpec, build_catalog_products, validate_catalog_records


class CatalogLifecycleStage(str, Enum):
    CREATED = "CREATED"
    UPLOADED = "UPLOADED"
    PENDING_REVIEW = "PENDING_REVIEW"
    APPROVED = "APPROVED"
    WABA_CONNECTED = "WABA_CONNECTED"
    WHATSAPP_VISIBLE = "WHATSAPP_VISIBLE"
    REJECTED = "REJECTED"
    BLOCKED = "BLOCKED"


def _digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def _audit_catalog_event(root_dir: Path, event: str, details: dict[str, Any]) -> None:
    try:
        log_path = root_dir / ".private" / "meta_catalog_sync_audit.jsonl"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event": event,
            "details": details,
        }
        with log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _safe_graph_request(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    headers: dict[str, str],
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
    max_attempts: int = 2,
) -> httpx.Response:
    """Executes Graph request with bounded 429 rate-limit retry (never leaks token)."""
    attempt = 0
    while True:
        attempt += 1
        resp = client.request(method, url, headers=headers, params=params, json=json_body)
        if resp.status_code == 429 and attempt < max_attempts:
            retry_after = resp.headers.get("Retry-After", "1")
            delay = min(5.0, float(retry_after)) if retry_after.isdigit() else 1.0
            time.sleep(delay)
            continue
        return resp


def discover_meta_commerce_assets(
    settings: Settings,
    *,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Strictly read-only discovery of Business Portfolio, WABA, phone numbers, and catalogs."""
    token = settings.meta_access_token.get_secret_value().strip() if settings.meta_access_token else ""
    version = (settings.meta_graph_api_version or "v18.0").strip()
    phone_id = (settings.meta_phone_number_id or "").strip()

    if not token:
        return {
            "checked": False,
            "token_valid": False,
            "reason": "META_ACCESS_TOKEN_MISSING",
            "businesses": [],
            "catalogs": [],
            "waba_catalogs": [],
        }
    if settings.environment == "test" and transport is None:
        return {
            "checked": False,
            "token_valid": False,
            "reason": "TEST_MODE_NO_LIVE_NETWORK",
            "businesses": [],
            "catalogs": [],
            "waba_catalogs": [],
        }

    headers = {"Authorization": f"Bearer {token}"}
    base = f"https://graph.facebook.com/{version}"
    with httpx.Client(timeout=8.0, transport=transport, follow_redirects=False, trust_env=False) as client:
        probe_target = phone_id or (settings.meta_waba_id or "me")
        probe_resp = _safe_graph_request(client, "GET", f"{base}/{probe_target}", headers=headers)
        if probe_resp.status_code != 200:
            err = (probe_resp.json().get("error") or {}) if probe_resp.headers.get("content-type", "").startswith("application/json") else {}
            return {
                "checked": True,
                "token_valid": False,
                "http_status": probe_resp.status_code,
                "error_code": err.get("code"),
                "error_type": err.get("type"),
                "businesses": [],
                "catalogs": [],
                "waba_catalogs": [],
            }

        biz_resp = _safe_graph_request(
            client,
            "GET",
            f"{base}/me/businesses",
            headers=headers,
            params={"fields": "id,name,verification_status"},
        )
        businesses = (biz_resp.json().get("data") or []) if biz_resp.status_code == 200 else []

        catalogs: list[dict[str, Any]] = []
        wabas: list[dict[str, Any]] = []
        for biz in businesses:
            bid = biz.get("id")
            if not bid:
                continue
            cat_r = _safe_graph_request(
                client,
                "GET",
                f"{base}/{bid}/owned_product_catalogs",
                headers=headers,
                params={"fields": "id,name,product_count"},
            )
            if cat_r.status_code == 200:
                for c in cat_r.json().get("data") or []:
                    catalogs.append({**c, "business_id": bid})
            waba_r = _safe_graph_request(
                client,
                "GET",
                f"{base}/{bid}/owned_whatsapp_business_accounts",
                headers=headers,
                params={"fields": "id,name,account_review_status"},
            )
            if waba_r.status_code == 200:
                wabas.extend(waba_r.json().get("data") or [])

        target_waba = (settings.meta_waba_id or "").strip() or (wabas[0]["id"] if wabas else "")
        waba_catalogs: list[dict[str, Any]] = []
        waba_phones: list[dict[str, Any]] = []
        if target_waba:
            wc_r = _safe_graph_request(client, "GET", f"{base}/{target_waba}/product_catalogs", headers=headers)
            if wc_r.status_code == 200:
                waba_catalogs = wc_r.json().get("data") or []
            wp_r = _safe_graph_request(
                client,
                "GET",
                f"{base}/{target_waba}/phone_numbers",
                headers=headers,
                params={"fields": "id,display_phone_number,verified_name,quality_rating"},
            )
            if wp_r.status_code == 200:
                waba_phones = wp_r.json().get("data") or []

        return {
            "checked": True,
            "token_valid": True,
            "http_status": 200,
            "businesses": businesses,
            "wabas": wabas,
            "waba_phones": waba_phones,
            "catalogs": catalogs,
            "waba_catalogs": waba_catalogs,
            "bot_number_verified": any(_digits(p.get("display_phone_number")) == CANONICAL_BOT_NUMBER for p in waba_phones),
        }


def plan_catalog_sync(
    products: list[MetaCatalogProductSpec],
    existing_remote_items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Computes an idempotent, strictly non-destructive create/update/unchanged plan."""
    by_retailer_id: dict[str, dict[str, Any]] = {
        str(item.get("retailer_id") or ""): item
        for item in existing_remote_items
        if item.get("retailer_id")
    }
    target_ids = {p.id for p in products}
    unrelated = [rid for rid in by_retailer_id.keys() if rid not in target_ids]

    actions: list[dict[str, Any]] = []
    for p in products:
        remote = by_retailer_id.get(p.id)
        if remote is None:
            actions.append({"sku": p.id, "action": "CREATE", "remote_id": None})
            continue
        remote_price = str(remote.get("price") or "")
        remote_name = str(remote.get("name") or "")
        remote_desc = str(remote.get("description") or "")
        changed = (
            remote_name != p.title
            or (remote_price and f"{p.price_idr}" not in re.sub(r"[^\d]", "", remote_price))
            or remote_desc != p.description
        )
        actions.append(
            {
                "sku": p.id,
                "action": "UPDATE" if changed else "UNCHANGED",
                "remote_id": remote.get("id"),
                "review_status": remote.get("review_status"),
            }
        )

    return {
        "create_count": sum(1 for a in actions if a["action"] == "CREATE"),
        "update_count": sum(1 for a in actions if a["action"] == "UPDATE"),
        "unchanged_count": sum(1 for a in actions if a["action"] == "UNCHANGED"),
        "unrelated_preserved_count": len(unrelated),
        "unrelated_skus_untouched": unrelated,
        "actions": actions,
    }


class MetaCatalogSyncClient:
    """Orchestrates validation, dry-run diffing, and fail-closed gated remote publication."""

    def __init__(
        self,
        settings: Settings,
        *,
        repo_root: Path,
        transport: httpx.BaseTransport | None = None,
    ):
        self.settings = settings
        self.repo_root = repo_root
        self.transport = transport

    def evaluate_remote_publish_gates(
        self,
        *,
        validation_report: dict[str, Any],
        discovery: dict[str, Any],
        meta_commerce_exemption_verified: bool = False,
        exemption_reference: str | None = None,
    ) -> dict[str, Any]:
        policy = evaluate_meta_commerce_policy(
            meta_commerce_exemption_verified=meta_commerce_exemption_verified,
            exemption_reference=exemption_reference,
        )
        blockers: list[str] = []
        if not policy.remote_publish_permitted:
            blockers.append(f"POLICY_BLOCKED:{policy.classification}")
        if not validation_report.get("valid_local_catalog"):
            blockers.append("LOCAL_CATALOG_VALIDATION_FAILED")
        if not validation_report.get("hosted_image_urls_verified"):
            blockers.append("HOSTED_HTTPS_IMAGE_URLS_NOT_VERIFIED")
        if not discovery.get("token_valid"):
            code = discovery.get("error_code") or discovery.get("reason") or "TOKEN_INVALID"
            blockers.append(f"META_TOKEN_BLOCKED:{code}")
        if not discovery.get("bot_number_verified"):
            blockers.append("BOT_NUMBER_OWNERSHIP_NOT_VERIFIED")
        if self.settings.experimental_baileys_enabled:
            blockers.append("BAILEYS_MUST_BE_DISABLED")
        return {
            "permitted": len(blockers) == 0,
            "blockers": blockers,
            "policy": policy.to_dict(),
        }

    def sync_catalog(
        self,
        *,
        publish: bool = False,
        catalog_id: str | None = None,
        waba_id: str | None = None,
        probe_remote_images: bool = False,
        meta_commerce_exemption_verified: bool = False,
        exemption_reference: str | None = None,
    ) -> dict[str, Any]:
        products = build_catalog_products()
        validation_report = validate_catalog_records(
            products,
            repo_root=self.repo_root,
            probe_remote_images=probe_remote_images,
            http_transport=self.transport,
        )
        discovery = discover_meta_commerce_assets(self.settings, transport=self.transport)
        gates = self.evaluate_remote_publish_gates(
            validation_report=validation_report,
            discovery=discovery,
            meta_commerce_exemption_verified=meta_commerce_exemption_verified,
            exemption_reference=exemption_reference,
        )

        target_catalog = (catalog_id or "").strip() or (
            discovery.get("catalogs", [{}])[0].get("id") if discovery.get("catalogs") else ""
        )
        target_waba = (waba_id or "").strip() or (self.settings.meta_waba_id or "")

        existing_remote_items: list[dict[str, Any]] = []
        if discovery.get("token_valid") and target_catalog:
            version = (self.settings.meta_graph_api_version or "v18.0").strip()
            token = self.settings.meta_access_token.get_secret_value().strip()
            with httpx.Client(timeout=8.0, transport=self.transport, follow_redirects=False, trust_env=False) as client:
                r = _safe_graph_request(
                    client,
                    "GET",
                    f"https://graph.facebook.com/{version}/{target_catalog}/products",
                    headers={"Authorization": f"Bearer {token}"},
                    params={"fields": "id,retailer_id,name,description,price,currency,availability,review_status"},
                )
                if r.status_code == 200:
                    existing_remote_items = r.json().get("data") or []

        plan = plan_catalog_sync(products, existing_remote_items)

        if not publish:
            result = {
                "mode": "DRY_RUN",
                "stage": CatalogLifecycleStage.CREATED.value if gates["permitted"] else CatalogLifecycleStage.BLOCKED.value,
                "publish_permitted": gates["permitted"],
                "blockers": gates["blockers"],
                "policy": gates["policy"],
                "validation": validation_report,
                "discovery": discovery,
                "plan": plan,
            }
            _audit_catalog_event(self.repo_root, "CATALOG_SYNC_DRY_RUN", {"blockers": gates["blockers"], "plan_create": plan["create_count"]})
            return result

        if not gates["permitted"]:
            _audit_catalog_event(self.repo_root, "CATALOG_PUBLISH_BLOCKED", {"blockers": gates["blockers"]})
            return {
                "mode": "PUBLISH_BLOCKED",
                "stage": CatalogLifecycleStage.BLOCKED.value,
                "publish_permitted": False,
                "blockers": gates["blockers"],
                "policy": gates["policy"],
                "validation": validation_report,
                "discovery": discovery,
                "plan": plan,
                "uploaded_count": 0,
            }

        # Conflict check: do NOT destructively replace a different linked WABA catalog
        linked_catalogs = discovery.get("waba_catalogs") or []
        if target_catalog and any(str(c.get("id")) != target_catalog for c in linked_catalogs):
            conflict_ids = [str(c.get("id")) for c in linked_catalogs]
            return {
                "mode": "PUBLISH_BLOCKED",
                "stage": CatalogLifecycleStage.BLOCKED.value,
                "publish_permitted": False,
                "blockers": [f"WABA_CATALOG_CONFLICT:{','.join(conflict_ids)}"],
                "uploaded_count": 0,
            }

        version = (self.settings.meta_graph_api_version or "v18.0").strip()
        token = self.settings.meta_access_token.get_secret_value().strip()
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        uploaded: list[dict[str, Any]] = []
        action_by_sku = {a["sku"]: a for a in plan["actions"]}

        with httpx.Client(timeout=8.0, transport=self.transport, follow_redirects=False, trust_env=False) as client:
            for item in products:
                act = action_by_sku[item.id]
                if act["action"] == "UNCHANGED":
                    uploaded.append({"sku": item.id, "action": "UNCHANGED", "remote_id": act["remote_id"]})
                    continue

                payload = {
                    "retailer_id": item.id,
                    "name": item.title,
                    "description": item.description.replace("\n", " "),
                    "availability": item.availability,
                    "condition": item.condition,
                    "price": item.price_idr,
                    "currency": item.currency,
                    "url": item.link,
                    "image_url": item.image_link,
                    "brand": item.brand,
                }
                if act["action"] == "UPDATE" and act["remote_id"]:
                    resp = _safe_graph_request(
                        client,
                        "POST",
                        f"https://graph.facebook.com/{version}/{act['remote_id']}",
                        headers=headers,
                        json_body=payload,
                    )
                else:
                    resp = _safe_graph_request(
                        client,
                        "POST",
                        f"https://graph.facebook.com/{version}/{target_catalog}/products",
                        headers=headers,
                        json_body=payload,
                    )
                if resp.status_code not in (200, 201):
                    _audit_catalog_event(self.repo_root, "CATALOG_UPSERT_FAILED", {"sku": item.id, "status": resp.status_code})
                    return {
                        "mode": "PUBLISH_PARTIAL_ERROR",
                        "stage": CatalogLifecycleStage.BLOCKED.value,
                        "failed_sku": item.id,
                        "http_status": resp.status_code,
                        "uploaded_count": len(uploaded),
                        "uploaded": uploaded,
                    }
                body = resp.json()
                uploaded.append({"sku": item.id, "action": act["action"], "remote_id": body.get("id") or act["remote_id"]})

            # Associate catalog to WABA only if not already associated
            waba_connected = any(str(c.get("id")) == target_catalog for c in linked_catalogs)
            if not waba_connected and target_waba and target_catalog:
                assoc = _safe_graph_request(
                    client,
                    "POST",
                    f"https://graph.facebook.com/{version}/{target_waba}/product_catalogs",
                    headers=headers,
                    json_body={"catalog_id": target_catalog},
                )
                waba_connected = assoc.status_code in (200, 201)

            # Query post-upload item review statuses honestly (never assume APPROVED immediately)
            verify_resp = _safe_graph_request(
                client,
                "GET",
                f"https://graph.facebook.com/{version}/{target_catalog}/products",
                headers={"Authorization": f"Bearer {token}"},
                params={"fields": "id,retailer_id,review_status"},
            )
            verified_items = (verify_resp.json().get("data") or []) if verify_resp.status_code == 200 else []

        statuses = {str(v.get("review_status") or "pending").lower() for v in verified_items}
        if any(s == "rejected" for s in statuses):
            stage = CatalogLifecycleStage.REJECTED
        elif verified_items and all(s == "approved" for s in statuses):
            stage = CatalogLifecycleStage.WABA_CONNECTED if waba_connected else CatalogLifecycleStage.APPROVED
        else:
            stage = CatalogLifecycleStage.PENDING_REVIEW

        _audit_catalog_event(
            self.repo_root,
            "CATALOG_PUBLISH_EXECUTED",
            {"catalog_id": target_catalog, "uploaded": len(uploaded), "stage": stage.value},
        )
        return {
            "mode": "PUBLISHED",
            "stage": stage.value,
            "publish_permitted": True,
            "catalog_id": target_catalog,
            "waba_id": target_waba,
            "waba_connected": waba_connected,
            "uploaded_count": len(uploaded),
            "uploaded": uploaded,
            "verified_review_items": verified_items,
            "unrelated_preserved_count": plan["unrelated_preserved_count"],
        }
