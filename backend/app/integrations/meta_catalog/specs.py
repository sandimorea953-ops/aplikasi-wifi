"""Canonical 10-product BiConnect catalog specifications, descriptions, and Meta feed builders."""
from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.domain.packages import BOT_PACKAGE_BY_CODE, BOT_PACKAGES, InternetPackage

CANONICAL_BUSINESS_NAME = "BiConnect"
CANONICAL_WEBSITE_BASE = "https://biconnect.click"
CANONICAL_BOT_NUMBER = "6285121114667"
CANONICAL_CUSTOMER_NUMBER = "6285899221961"
COVERAGE_AREA_LABEL = "area terjangkau jaringan Wi-Fi hotspot BiConnect (cakupan Batalyon B Pelopor)"
PLANNED_IMAGE_BASE_URL = "https://biconnect.click/catalog-assets/images"

# Confirmed M33 operator truth table (SKU -> Title, Quota label, Duration label, Devices, Price IDR)
APPROVED_M33_CATALOG_TABLE: dict[str, tuple[str, str, str, int, int]] = {
    "BOT_8JAM_2GB": ("BiConnect WiFi 2 GB — 8 Jam", "2 GB", "8 Jam", 1, 5000),
    "BOT_1HARI_5GB": ("BiConnect WiFi 5 GB — 1 Hari", "5 GB", "1 Hari", 1, 10000),
    "BOT_3HARI_15GB": ("BiConnect WiFi 15 GB — 3 Hari", "15 GB", "3 Hari", 1, 20000),
    "BOT_7HARI_30GB": ("BiConnect WiFi 30 GB — 7 Hari", "30 GB", "7 Hari", 1, 30000),
    "BOT_14HARI_50GB": ("BiConnect WiFi 50 GB — 14 Hari", "50 GB", "14 Hari", 1, 50000),
    "BOT_30HARI_80GB": ("BiConnect WiFi 80 GB — 30 Hari", "80 GB", "30 Hari", 1, 80000),
    "BOT_30HARI_100GB": ("BiConnect WiFi 100 GB — 30 Hari", "100 GB", "30 Hari", 1, 100000),
    "BOT_30HARI_150GB_1HP": ("BiConnect WiFi 150 GB — 30 Hari (1 HP)", "150 GB", "30 Hari", 1, 35000),
    "BOT_2AKUN_150GB": ("BiConnect WiFi 150 GB — 30 Hari (2 HP)", "150 GB", "30 Hari", 2, 150000),
    "BOT_3AKUN_200GB": ("BiConnect WiFi 200 GB — 30 Hari (3 HP)", "200 GB", "30 Hari", 3, 200000),
}

FORBIDDEN_DESCRIPTION_CLAIMS: tuple[str, ...] = (
    "unlimited",
    "tanpa batas",
    "kecepatan dijamin",
    "jaminan kecepatan",
    "seluruh indonesia",
    "nationwide",
    "dikirim ke alamat",
    "pengiriman fisik",
    "aktivasi otomatis dijamin",
)

META_CSV_COLUMNS: tuple[str, ...] = (
    "id",
    "title",
    "description",
    "availability",
    "condition",
    "price",
    "link",
    "image_link",
    "brand",
)


@dataclass(frozen=True)
class MetaCatalogProductSpec:
    id: str
    title: str
    description: str
    availability: str
    condition: str
    price_idr: int
    price: str
    currency: str
    quota_label: str
    quota_mb: int
    duration_label: str
    duration_minutes: int
    max_devices: int
    speed_mbps: int
    shared_quota: bool
    link: str
    image_link: str
    local_image_png: str
    local_image_svg: str
    brand: str
    product_kind: str


def format_idr(amount: int) -> str:
    return "Rp" + f"{amount:,}".replace(",", ".")


def build_product_description(
    *,
    title: str,
    quota_label: str,
    duration_label: str,
    max_devices: int,
    price_idr: int,
    shared_quota: bool,
    speed_mbps: int,
) -> str:
    """Generates accurate, non-misleading Indonesian catalog copy grounded in project data."""
    device_note = (
        f"hingga {max_devices} perangkat secara bersamaan (kuota bersama)"
        if shared_quota or max_devices > 1
        else "1 perangkat aktif per voucher"
    )
    price_str = format_idr(price_idr)
    return (
        f"{title} — Paket voucher akses internet hotspot Wi-Fi BiConnect.\n"
        f"Rincian Paket: Kuota {quota_label}, masa aktif {duration_label}, "
        f"batas pemakaian {device_note}, profil kecepatan hingga {speed_mbps} Mbps, harga {price_str}.\n"
        f"Cara Pakai: Pilih paket di WhatsApp resmi BiConnect ({CANONICAL_BOT_NUMBER}) atau {CANONICAL_WEBSITE_BASE}/paket, "
        f"selesaikan verifikasi pembayaran resmi, lalu masukkan kredensial voucher pada portal login Wi-Fi di {COVERAGE_AREA_LABEL}.\n"
        f"Ketentuan Berlaku: Masa aktif dihitung sejak voucher digunakan/diaktifkan sesuai kebijakan sistem hotspot; "
        f"kuota dan durasi tidak dapat dipindah ke luar cakupan Wi-Fi BiConnect; voucher diberikan dalam bentuk akses digital "
        f"(tanpa pengiriman barang/kurir) setelah pembayaran terverifikasi dan bergantung pada ketersediaan jaringan.\n"
        f"Bantuan Pelanggan: Hubungi WhatsApp resmi {CANONICAL_BOT_NUMBER} atau lihat panduan di {CANONICAL_WEBSITE_BASE}/cara-pembelian."
    )


def validate_description_safety(text: str) -> list[str]:
    low = (text or "").lower()
    return [claim for claim in FORBIDDEN_DESCRIPTION_CLAIMS if claim in low]


def build_catalog_products(image_base_url: str = PLANNED_IMAGE_BASE_URL) -> list[MetaCatalogProductSpec]:
    """Builds and strictly cross-checks all 10 Meta catalog entries against BOT_PACKAGES."""
    if len(BOT_PACKAGES) != 10:
        raise ValueError(f"Expected 10 BOT_PACKAGES, found {len(BOT_PACKAGES)}")

    clean_img_base = image_base_url.rstrip("/")
    items: list[MetaCatalogProductSpec] = []
    seen_skus: set[str] = set()

    for pkg in BOT_PACKAGES:
        if pkg.code in seen_skus:
            raise ValueError(f"Duplicate SKU detected: {pkg.code}")
        seen_skus.add(pkg.code)

        if pkg.code not in APPROVED_M33_CATALOG_TABLE:
            raise ValueError(f"SKU {pkg.code} missing from APPROVED_M33_CATALOG_TABLE")
        title, quota_label, duration_label, exp_devices, exp_price = APPROVED_M33_CATALOG_TABLE[pkg.code]

        if pkg.price_idr != exp_price:
            raise ValueError(f"Price mismatch for {pkg.code}: domain={pkg.price_idr} expected={exp_price}")
        if pkg.max_devices != exp_devices:
            raise ValueError(f"Device count mismatch for {pkg.code}: domain={pkg.max_devices} expected={exp_devices}")

        desc = build_product_description(
            title=title,
            quota_label=quota_label,
            duration_label=duration_label,
            max_devices=pkg.max_devices,
            price_idr=pkg.price_idr,
            shared_quota=pkg.shared_quota,
            speed_mbps=pkg.speed_mbps,
        )
        violations = validate_description_safety(desc)
        if violations:
            raise ValueError(f"Forbidden claims detected in description for {pkg.code}: {violations}")

        items.append(
            MetaCatalogProductSpec(
                id=pkg.code,
                title=title,
                description=desc,
                availability="in stock",
                condition="new",
                price_idr=pkg.price_idr,
                price=f"{pkg.price_idr} IDR",
                currency="IDR",
                quota_label=quota_label,
                quota_mb=pkg.quota_mb,
                duration_label=duration_label,
                duration_minutes=pkg.duration_minutes,
                max_devices=pkg.max_devices,
                speed_mbps=pkg.speed_mbps,
                shared_quota=pkg.shared_quota,
                link=f"{CANONICAL_WEBSITE_BASE}/paket?sku={pkg.code}",
                image_link=f"{clean_img_base}/{pkg.code}.png",
                local_image_png=f"integrations/meta_catalog/images/{pkg.code}.png",
                local_image_svg=f"integrations/meta_catalog/images/{pkg.code}.svg",
                brand=CANONICAL_BUSINESS_NAME,
                product_kind="prepaid_digital_wifi_access_voucher",
            )
        )

    return items


def check_https_url_syntax(url: str) -> bool:
    parsed = urlsplit(url)
    return parsed.scheme == "https" and bool(parsed.netloc) and parsed.hostname not in ("localhost", "127.0.0.1", "::1")


def verify_hosted_image_urls(
    products: list[MetaCatalogProductSpec],
    *,
    transport: httpx.BaseTransport | None = None,
    timeout_seconds: float = 5.0,
) -> dict[str, Any]:
    """Checks whether product image_link URLs resolve over live HTTPS (never fabricates 200 OK)."""
    results: dict[str, Any] = {}
    all_ok = True
    with httpx.Client(timeout=timeout_seconds, transport=transport, follow_redirects=False, trust_env=False) as client:
        for item in products:
            try:
                resp = client.head(item.image_link)
                ok = 200 <= resp.status_code < 300
                results[item.id] = {
                    "url": item.image_link,
                    "http_status": resp.status_code,
                    "reachable": ok,
                }
                if not ok:
                    all_ok = False
            except httpx.HTTPError as exc:
                results[item.id] = {
                    "url": item.image_link,
                    "http_status": None,
                    "reachable": False,
                    "error": type(exc).__name__,
                }
                all_ok = False
    return {"all_reachable": all_ok, "items": results}


def validate_catalog_records(
    products: list[MetaCatalogProductSpec],
    *,
    repo_root: Path,
    probe_remote_images: bool = False,
    http_transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Runs deterministic schema, canonical price, asset file, description, and URL checks."""
    issues: list[str] = []
    if len(products) != 10:
        issues.append(f"Expected 10 catalog records, got {len(products)}")

    seen: set[str] = set()
    per_item: dict[str, dict[str, Any]] = {}
    for p in products:
        item_issues: list[str] = []
        if p.id in seen:
            item_issues.append("duplicate_sku")
        seen.add(p.id)
        if not re.fullmatch(r"BOT_[A-Z0-9_]+", p.id):
            item_issues.append("invalid_sku_format")
        pkg: InternetPackage | None = BOT_PACKAGE_BY_CODE.get(p.id)
        if pkg is None:
            item_issues.append("missing_in_canonical_registry")
        else:
            if p.price_idr != pkg.price_idr:
                item_issues.append(f"price_drift:{p.price_idr}!={pkg.price_idr}")
            if p.quota_mb != pkg.quota_mb:
                item_issues.append(f"quota_drift:{p.quota_mb}!={pkg.quota_mb}")
            if p.duration_minutes != pkg.duration_minutes:
                item_issues.append(f"duration_drift:{p.duration_minutes}!={pkg.duration_minutes}")
            if p.max_devices != pkg.max_devices:
                item_issues.append(f"device_drift:{p.max_devices}!={pkg.max_devices}")
        if p.price != f"{p.price_idr} IDR" or p.currency != "IDR":
            item_issues.append("invalid_meta_price_format")
        if not check_https_url_syntax(p.link):
            item_issues.append("invalid_landing_https_url")
        if not check_https_url_syntax(p.image_link):
            item_issues.append("invalid_image_https_url")
        if len(p.title) > 150 or not p.title.strip():
            item_issues.append("invalid_title_length")
        if len(p.description) > 5000 or not p.description.strip():
            item_issues.append("invalid_description_length")
        claims = validate_description_safety(p.description)
        if claims:
            item_issues.append(f"forbidden_claims:{','.join(claims)}")

        png_path = repo_root / p.local_image_png
        svg_path = repo_root / p.local_image_svg
        png_exists = png_path.is_file() and png_path.stat().st_size > 1024
        svg_exists = svg_path.is_file() and svg_path.stat().st_size > 512
        if not png_exists:
            item_issues.append("missing_local_png")
        if not svg_exists:
            item_issues.append("missing_local_svg")

        per_item[p.id] = {
            "price_idr": p.price_idr,
            "local_png_ready": png_exists,
            "local_svg_ready": svg_exists,
            "png_sha256": hashlib.sha256(png_path.read_bytes()).hexdigest() if png_exists else None,
            "issues": item_issues,
        }
        issues.extend([f"{p.id}:{i}" for i in item_issues])

    remote_probe = (
        verify_hosted_image_urls(products, transport=http_transport)
        if probe_remote_images
        else {"all_reachable": False, "checked": False, "reason": "NOT_PROBED"}
    )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "valid_local_catalog": len(issues) == 0,
        "item_count": len(products),
        "issues": issues,
        "hosted_image_urls_verified": bool(remote_probe.get("all_reachable")),
        "hosted_image_probe": remote_probe,
        "items": per_item,
    }


def write_catalog_feed_artifacts(
    output_dir: Path,
    products: list[MetaCatalogProductSpec],
    *,
    validation_report: dict[str, Any],
    policy_assessment: dict[str, Any],
) -> dict[str, Path]:
    """Writes deterministic catalog.csv, catalog.json, catalog_manifest.json, and validation_report.json."""
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "catalog.csv"
    json_path = output_dir / "catalog.json"
    manifest_path = output_dir / "catalog_manifest.json"
    report_path = output_dir / "validation_report.json"

    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(META_CSV_COLUMNS))
        writer.writeheader()
        for item in products:
            writer.writerow(
                {
                    "id": item.id,
                    "title": item.title,
                    "description": item.description.replace("\n", " "),
                    "availability": item.availability,
                    "condition": item.condition,
                    "price": item.price,
                    "link": item.link,
                    "image_link": item.image_link,
                    "brand": item.brand,
                }
            )

    json_payload = {
        "schema_version": "meta-commerce-feed-v1",
        "business_name": CANONICAL_BUSINESS_NAME,
        "website": CANONICAL_WEBSITE_BASE,
        "whatsapp_bot": CANONICAL_BOT_NUMBER,
        "currency": "IDR",
        "item_count": len(products),
        "items": [asdict(p) for p in products],
    }
    json_path.write_text(json.dumps(json_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    manifest_payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "business_name": CANONICAL_BUSINESS_NAME,
        "whatsapp_bot": CANONICAL_BOT_NUMBER,
        "test_customer": CANONICAL_CUSTOMER_NUMBER,
        "sku_count": len(products),
        "skus": [p.id for p in products],
        "prices_idr": {p.id: p.price_idr for p in products},
        "policy_classification": policy_assessment.get("classification"),
        "hosted_image_urls_verified": validation_report.get("hosted_image_urls_verified", False),
        "feed_sha256": {
            "catalog.csv": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
            "catalog.json": hashlib.sha256(json_path.read_bytes()).hexdigest(),
        },
        "images_qa_sheet": "integrations/meta_catalog/images/visual_qa_sheet.png",
    }
    manifest_path.write_text(json.dumps(manifest_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report_path.write_text(json.dumps(validation_report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    return {
        "csv": csv_path,
        "json": json_path,
        "manifest": manifest_path,
        "validation_report": report_path,
    }
