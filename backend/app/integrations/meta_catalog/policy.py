"""Meta Commerce & WhatsApp Business Policy Eligibility Evaluator (M33 Phase 3)."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal

from .specs import CANONICAL_BOT_NUMBER, CANONICAL_WEBSITE_BASE, MetaCatalogProductSpec, format_idr

PolicyClassification = Literal[
    "COMMERCE_ELIGIBLE",
    "COMMERCE_NOT_ELIGIBLE",
    "COMMERCE_ELIGIBILITY_UNCONFIRMED",
]


@dataclass(frozen=True)
class MetaCommercePolicyAssessment:
    classification: PolicyClassification
    remote_publish_permitted: bool
    product_category: str
    policy_summary: str
    restrictions: list[str]
    required_clarification: list[str]
    compliant_alternative_flow: str

    def to_dict(self) -> dict:
        return asdict(self)


def evaluate_meta_commerce_policy(
    *,
    meta_commerce_exemption_verified: bool = False,
    exemption_reference: str | None = None,
) -> MetaCommercePolicyAssessment:
    """Evaluates whether prepaid electronic WiFi vouchers are eligible for Meta Commerce catalogs.

    Under Meta's Commerce Policy & WhatsApp Business Messaging Policy:
    - Digital services, digital products, digital subscriptions, and digital vouchers/codes
      delivered electronically without physical shipment are restricted from standard native
      Meta Commerce Manager shops/catalogs unless a written Meta/BSP exemption is verified.
    - Misclassifying vouchers as physical goods violates Meta policy and risks permanent ban.
    """
    if meta_commerce_exemption_verified and (exemption_reference or "").strip():
        return MetaCommercePolicyAssessment(
            classification="COMMERCE_ELIGIBLE",
            remote_publish_permitted=True,
            product_category="prepaid_digital_wifi_access_voucher",
            policy_summary=f"Written Meta Commerce exemption verified ({exemption_reference}).",
            restrictions=[],
            required_clarification=[],
            compliant_alternative_flow="Direct Commerce Manager sync permitted under verified exemption.",
        )

    return MetaCommercePolicyAssessment(
        classification="COMMERCE_NOT_ELIGIBLE",
        remote_publish_permitted=False,
        product_category="prepaid_digital_wifi_access_voucher",
        policy_summary=(
            "Prepaid electronic WiFi access vouchers are intangible digital services / vouchers "
            "governed by Meta Commerce Policy Digital Services & Products and Vouchers restrictions, "
            "and WABA 938285798175147 already carries an unverified 131031 policy restriction."
        ),
        restrictions=[
            "Meta Commerce Policy restricts digital content, digital subscriptions, and digital vouchers/codes on Commerce Manager & WhatsApp catalog checkout.",
            "Prepaid WiFi vouchers must NOT be misclassified as physical electronics goods to bypass review.",
            "WABA 938285798175147 historical policy lock 131031 status remains unverified while Graph token is expired (HTTP 401 code 190).",
        ],
        required_clarification=[
            "Obtain Meta Business Support / BSP written confirmation whether prepaid local WiFi hotspot access vouchers qualify under Messaging Service / Telecom exemption in Indonesia.",
            "Resolve WABA 938285798175147 restriction 131031 cleanly in Meta Business Support Home before enabling any Commerce catalog linking.",
        ],
        compliant_alternative_flow=(
            f"Use compliant WhatsApp Business customer-care/navigation messages (no prohibited Commerce Manager checkout) "
            f"linking directly to {CANONICAL_WEBSITE_BASE}/paket."
        ),
    )


def build_compliant_whatsapp_web_catalog_message(products: list[MetaCatalogProductSpec]) -> str:
    """Builds a policy-compliant WhatsApp message linking to BiConnect's official web catalog."""
    lines = [
        "*Katalog Resmi Paket Wi-Fi BiConnect*",
        f"Lihat detail & pesan langsung melalui website resmi kami: {CANONICAL_WEBSITE_BASE}/paket",
        "",
    ]
    for idx, item in enumerate(products, start=1):
        lines.append(
            f"{idx}. *{item.title}* — {format_idr(item.price_idr)} "
            f"({item.quota_label} / {item.duration_label} / {item.max_devices} HP)"
        )
    lines.extend(
        [
            "",
            f"Panduan pembelian: {CANONICAL_WEBSITE_BASE}/cara-pembelian",
            f"Bantuan WhatsApp resmi: wa.me/{CANONICAL_BOT_NUMBER}",
        ]
    )
    return "\n".join(lines)
