"""BiConnect M34 Extension — Read-Only WhatsApp & Baileys Catalog Health Endpoints."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Request

from app.core.config import Settings, get_settings
from app.domain.customer_store import CustomerDataStore
from app.services.baileys_catalog_lifecycle import BaileysCatalogLifecycleManager

router = APIRouter(tags=["WhatsApp & Catalog Health"], include_in_schema=False)

_REPO_ROOT = Path(__file__).resolve().parents[3]


def _resolve_settings(request: Request) -> Settings:
    settings = getattr(request.app.state, "settings", None)
    return settings if settings is not None else get_settings()


def _resolve_lifecycle(request: Request, settings: Settings = Depends(_resolve_settings)) -> BaileysCatalogLifecycleManager:
    existing = getattr(request.app.state, "baileys_lifecycle", None)
    if existing is not None:
        return existing
    store = CustomerDataStore(db_path=getattr(settings, "vault_db_path", None))
    return BaileysCatalogLifecycleManager(settings=settings, store=store, repo_root=_REPO_ROOT)


@router.get("/health/whatsapp")
def get_whatsapp_health(
    manager: BaileysCatalogLifecycleManager = Depends(_resolve_lifecycle),
) -> dict[str, Any]:
    """Read-only WhatsApp Baileys connection & activation state (never leaks session secrets)."""
    return manager.get_whatsapp_health()


@router.get("/health/whatsapp/catalog")
def get_whatsapp_catalog_health(
    manager: BaileysCatalogLifecycleManager = Depends(_resolve_lifecycle),
) -> dict[str, Any]:
    """Read-only WhatsApp Baileys conversational catalog state & registered SKUs."""
    return manager.get_whatsapp_catalog_health()
