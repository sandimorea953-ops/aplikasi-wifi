"""Deterministic BiConnect Meta Catalog Visual Card SVG & PNG Generator (M33 Phase 4)."""
from __future__ import annotations

from html import escape
from pathlib import Path
import shutil
import subprocess
from typing import Any

from .specs import MetaCatalogProductSpec, format_idr


def build_product_card_svg(spec: MetaCatalogProductSpec) -> str:
    """Generates a deterministic 1080x1080 SVG card matching official BiConnect dark navy/blue branding."""
    price_str = format_idr(spec.price_idr)
    device_label = f"{spec.max_devices} Perangkat"
    shared_note = "Kuota Bersama" if spec.shared_quota else "1 Akun Aktif"

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="1080" viewBox="0 0 1080 1080">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#081124"/>
      <stop offset="55%" stop-color="#10223f"/>
      <stop offset="100%" stop-color="#173b6e"/>
    </linearGradient>
    <radialGradient id="glow" cx="82%" cy="18%" r="55%">
      <stop offset="0%" stop-color="#1764ec" stop-opacity="0.45"/>
      <stop offset="100%" stop-color="#10223f" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="priceCard" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#1764ec"/>
      <stop offset="100%" stop-color="#0d4dc2"/>
    </linearGradient>
  </defs>

  <!-- Canvas Background -->
  <rect width="1080" height="1080" fill="url(#bg)"/>
  <rect width="1080" height="1080" fill="url(#glow)"/>
  <circle cx="910" cy="180" r="240" fill="none" stroke="#518daf" stroke-opacity="0.22" stroke-width="2"/>
  <circle cx="910" cy="180" r="170" fill="none" stroke="#7ce4ee" stroke-opacity="0.18" stroke-width="2"/>

  <!-- Official BiConnect Brand Header (verbatim favicon geometry + wordmark) -->
  <g transform="translate(84,78)">
    <rect width="78" height="78" rx="20" fill="#1764ec"/>
    <g transform="scale(1.21875)" fill="none" stroke="#ffffff" stroke-width="4" stroke-linecap="round">
      <path d="M14 27q18-15 36 0M21 35q11-9 22 0M28 43q4-3 8 0"/>
    </g>
    <circle cx="39" cy="59.7" r="3.3" fill="#ffffff"/>
    <text x="102" y="34" fill="#ffffff" font-family="Segoe UI, Arial, sans-serif" font-weight="700" font-size="36" letter-spacing="0.5">BiConnect</text>
    <text x="102" y="64" fill="#7ce4ee" font-family="Segoe UI, Arial, sans-serif" font-weight="600" font-size="18" letter-spacing="3">VOUCHER WIFI HOTSPOT</text>
  </g>

  <!-- Top-right SKU Pill -->
  <g transform="translate(658,86)">
    <rect width="338" height="54" rx="27" fill="#0d1b36" stroke="#2f66c8" stroke-width="2"/>
    <text x="169" y="34" text-anchor="middle" fill="#b7d4ff" font-family="Consolas, monospace" font-weight="700" font-size="21">{escape(spec.id)}</text>
  </g>

  <!-- Main Card Frame -->
  <rect x="84" y="214" width="912" height="538" rx="34" fill="#0d1933" fill-opacity="0.88" stroke="#294b82" stroke-width="2"/>

  <!-- Hero Element: Quota -->
  <text x="132" y="302" fill="#7ce4ee" font-family="Segoe UI, Arial, sans-serif" font-weight="700" font-size="24" letter-spacing="3.5">KUOTA DATA INTERNET</text>
  <text x="128" y="476" fill="#ffffff" font-family="Segoe UI, Arial, sans-serif" font-weight="800" font-size="168" letter-spacing="-3">{escape(spec.quota_label)}</text>

  <!-- Secondary Emphasis: Duration & Devices -->
  <g transform="translate(132,538)">
    <rect width="398" height="142" rx="22" fill="#13264c" stroke="#2c5394" stroke-width="1.5"/>
    <text x="28" y="44" fill="#8fb3e8" font-family="Segoe UI, Arial, sans-serif" font-weight="600" font-size="20" letter-spacing="1.5">MASA AKTIF</text>
    <text x="28" y="106" fill="#ffffff" font-family="Segoe UI, Arial, sans-serif" font-weight="700" font-size="52">{escape(spec.duration_label)}</text>
  </g>

  <g transform="translate(554,538)">
    <rect width="394" height="142" rx="22" fill="#13264c" stroke="#2c5394" stroke-width="1.5"/>
    <text x="28" y="44" fill="#8fb3e8" font-family="Segoe UI, Arial, sans-serif" font-weight="600" font-size="20" letter-spacing="1.5">KAPASITAS AKSES</text>
    <text x="28" y="96" fill="#ffffff" font-family="Segoe UI, Arial, sans-serif" font-weight="700" font-size="42">{escape(device_label)}</text>
    <text x="28" y="126" fill="#7ce4ee" font-family="Segoe UI, Arial, sans-serif" font-weight="600" font-size="18">{escape(shared_note)} · Profil hingga {spec.speed_mbps} Mbps</text>
  </g>

  <!-- Price CTA Banner -->
  <rect x="84" y="792" width="912" height="146" rx="28" fill="url(#priceCard)"/>
  <text x="132" y="846" fill="#cfe2ff" font-family="Segoe UI, Arial, sans-serif" font-weight="600" font-size="22" letter-spacing="2">HARGA RESMI VOUCHER</text>
  <text x="132" y="910" fill="#ffffff" font-family="Segoe UI, Arial, sans-serif" font-weight="800" font-size="68">{escape(price_str)}</text>
  <text x="948" y="878" text-anchor="end" fill="#e6f0ff" font-family="Segoe UI, Arial, sans-serif" font-weight="600" font-size="24">biconnect.click/paket</text>

  <!-- Accurate Footer Disclaimer -->
  <text x="540" y="1008" text-anchor="middle" fill="#8ea7ca" font-family="Segoe UI, Arial, sans-serif" font-weight="500" font-size="21">Berlaku di area jaringan Wi-Fi BiConnect · Verifikasi &amp; info resmi: WhatsApp 6285121114667</text>
</svg>
"""


def build_visual_qa_html(products: list[MetaCatalogProductSpec]) -> str:
    """Builds a 5x2 visual QA sheet HTML referencing the 10 SKU cards."""
    cards = "\n".join(
        f"""
        <div class="qa-card">
          <img src="./{escape(p.id)}.png" alt="{escape(p.title)}" onerror="this.src='./{escape(p.id)}.svg'" />
          <div class="qa-meta">
            <strong>{escape(p.id)}</strong>
            <span>{escape(p.title)}</span>
            <span class="qa-price">{escape(format_idr(p.price_idr))} · {escape(p.quota_label)} · {escape(p.duration_label)} · {p.max_devices} HP</span>
          </div>
        </div>
        """
        for p in products
    )
    return f"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8"/>
  <title>BiConnect M33 Catalog Visual QA Sheet</title>
  <style>
    body {{
      margin: 0;
      padding: 36px;
      background: #060d1c;
      color: #f4f7ff;
      font-family: "Segoe UI", Arial, sans-serif;
    }}
    h1 {{ margin: 0 0 6px; font-size: 28px; }}
    p {{ margin: 0 0 24px; color: #9cb4d8; font-size: 15px; }}
    .grid {{
      display: grid;
      grid-template-columns: repeat(5, 1fr);
      gap: 20px;
    }}
    .qa-card {{
      background: #0e1a33;
      border: 1px solid #26457a;
      border-radius: 16px;
      padding: 12px;
    }}
    .qa-card img {{
      width: 100%;
      aspect-ratio: 1 / 1;
      border-radius: 10px;
      display: block;
    }}
    .qa-meta {{
      margin-top: 10px;
      display: flex;
      flex-direction: column;
      gap: 3px;
      font-size: 12px;
    }}
    .qa-meta strong {{ color: #7ce4ee; font-family: Consolas, monospace; font-size: 13px; }}
    .qa-price {{ color: #cbdcf5; }}
  </style>
</head>
<body>
  <h1>BiConnect Official WhatsApp &amp; Web Catalog — Visual QA Sheet (10 SKUs)</h1>
  <p>BOT: 6285121114667 · Website: https://biconnect.click/paket · Currency: IDR · Brand System: Navy/Blue SVG Cards</p>
  <div class="grid">
    {cards}
  </div>
</body>
</html>
"""


def generate_svg_and_qa_assets(images_dir: Path, products: list[MetaCatalogProductSpec]) -> dict[str, Path]:
    """Writes all 10 deterministic SVG product cards and the Visual QA HTML sheet."""
    images_dir.mkdir(parents=True, exist_ok=True)
    generated: dict[str, Path] = {}
    for item in products:
        svg_path = images_dir / f"{item.id}.svg"
        svg_path.write_text(build_product_card_svg(item), encoding="utf-8")
        generated[item.id] = svg_path
    qa_html = images_dir / "visual_qa_sheet.html"
    qa_html.write_text(build_visual_qa_html(products), encoding="utf-8")
    generated["visual_qa_sheet_html"] = qa_html
    return generated


def render_png_assets(
    repo_root: Path,
    images_dir: Path,
    products: list[MetaCatalogProductSpec],
) -> dict[str, Any]:
    """Renders 1080x1080 PNG product cards & QA sheet using headless Chrome/Edge via local Playwright."""
    node_bin = shutil.which("node")
    playwright_entry = repo_root / "public-web" / "node_modules" / "playwright" / "index.mjs"
    if not node_bin or not playwright_entry.is_file():
        return {"rendered": False, "reason": "NODE_OR_PLAYWRIGHT_UNAVAILABLE"}

    render_script = images_dir.parent / "render_images.mjs"
    render_script.write_text(
        """import { existsSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { resolve, join } from 'node:path';

const [, , playwrightPath, imagesDir, ...skus] = process.argv;
const { chromium } = await import(pathToFileURL(resolve(playwrightPath)).href);

const browserCandidates = [
  'C:\\\\Program Files\\\\Google\\\\Chrome\\\\Application\\\\chrome.exe',
  'C:\\\\Program Files (x86)\\\\Microsoft\\\\Edge\\\\Application\\\\msedge.exe',
  'C:\\\\Program Files\\\\Microsoft\\\\Edge\\\\Application\\\\msedge.exe',
];
const executablePath = browserCandidates.find((p) => existsSync(p));
const launchOpts = executablePath ? { executablePath } : { channel: 'msedge' };

const browser = await chromium.launch(launchOpts);
try {
  const page = await browser.newPage({ viewport: { width: 1080, height: 1080 }, deviceScaleFactor: 1 });
  for (const sku of skus) {
    const svgUrl = pathToFileURL(join(imagesDir, `${sku}.svg`)).href;
    await page.goto(svgUrl, { waitUntil: 'load' });
    await page.screenshot({ path: join(imagesDir, `${sku}.png`), type: 'png' });
  }
  const qaPage = await browser.newPage({ viewport: { width: 1920, height: 1180 }, deviceScaleFactor: 1 });
  await qaPage.goto(pathToFileURL(join(imagesDir, 'visual_qa_sheet.html')).href, { waitUntil: 'networkidle' });
  await qaPage.screenshot({ path: join(imagesDir, 'visual_qa_sheet.png'), type: 'png', fullPage: true });
} finally {
  await browser.close();
}
console.log('RENDERED_PNG_COUNT=' + skus.length);
""",
        encoding="utf-8",
    )

    cmd = [node_bin, str(render_script), str(playwright_entry), str(images_dir), *[p.id for p in products]]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=90)
    if proc.returncode != 0:
        return {
            "rendered": False,
            "returncode": proc.returncode,
            "stderr": (proc.stderr or "")[:400],
        }
    return {
        "rendered": True,
        "count": len(products),
        "qa_png": str(images_dir / "visual_qa_sheet.png"),
    }
