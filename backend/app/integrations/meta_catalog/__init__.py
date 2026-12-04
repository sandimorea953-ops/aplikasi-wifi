"""BiConnect M33 — Official Meta Commerce & WhatsApp Catalog Automation Package."""

from .images import build_product_card_svg, build_visual_qa_html, generate_svg_and_qa_assets, render_png_assets
from .policy import (
    MetaCommercePolicyAssessment,
    build_compliant_whatsapp_web_catalog_message,
    evaluate_meta_commerce_policy,
)
from .specs import (
    APPROVED_M33_CATALOG_TABLE,
    CANONICAL_BOT_NUMBER,
    CANONICAL_CUSTOMER_NUMBER,
    CANONICAL_WEBSITE_BASE,
    MetaCatalogProductSpec,
    build_catalog_products,
    validate_catalog_records,
    write_catalog_feed_artifacts,
)
from .sync import (
    CatalogLifecycleStage,
    MetaCatalogSyncClient,
    discover_meta_commerce_assets,
    plan_catalog_sync,
)

__all__ = [
    "APPROVED_M33_CATALOG_TABLE",
    "CANONICAL_BOT_NUMBER",
    "CANONICAL_CUSTOMER_NUMBER",
    "CANONICAL_WEBSITE_BASE",
    "CatalogLifecycleStage",
    "MetaCatalogProductSpec",
    "MetaCatalogSyncClient",
    "MetaCommercePolicyAssessment",
    "build_catalog_products",
    "build_compliant_whatsapp_web_catalog_message",
    "build_product_card_svg",
    "build_visual_qa_html",
    "discover_meta_commerce_assets",
    "evaluate_meta_commerce_policy",
    "generate_svg_and_qa_assets",
    "plan_catalog_sync",
    "render_png_assets",
    "validate_catalog_records",
    "write_catalog_feed_artifacts",
]
