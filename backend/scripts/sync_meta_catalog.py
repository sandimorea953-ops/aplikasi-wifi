#!/usr/bin/env python3
"""BiConnect M33 — Official Meta Catalog Generator, Validator & Sync CLI.

Commands:
    python backend/scripts/sync_meta_catalog.py --generate-images
    python backend/scripts/sync_meta_catalog.py --validate
    python backend/scripts/sync_meta_catalog.py --dry-run
    python backend/scripts/sync_meta_catalog.py --discover
    python backend/scripts/sync_meta_catalog.py --publish
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT_DIR / "backend"
VENV_SITE_PACKAGES = BACKEND_DIR / ".venv" / "Lib" / "site-packages"
for p in (BACKEND_DIR, VENV_SITE_PACKAGES):
    if p.exists() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.core.config import Settings  # noqa: E402
from app.integrations.meta_catalog import (  # noqa: E402
    MetaCatalogSyncClient,
    build_catalog_products,
    discover_meta_commerce_assets,
    evaluate_meta_commerce_policy,
    generate_svg_and_qa_assets,
    render_png_assets,
    validate_catalog_records,
    write_catalog_feed_artifacts,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="BiConnect M33 Official Meta Catalog CLI")
    parser.add_argument("--generate-images", action="store_true", help="Generate all 10 SVG/PNG product cards + Visual QA sheet")
    parser.add_argument("--validate", action="store_true", help="Validate 10 SKUs, descriptions, assets, and generate CSV/JSON feeds")
    parser.add_argument("--discover", action="store_true", help="Run strictly read-only Meta Graph API Business/WABA/Catalog discovery")
    parser.add_argument("--dry-run", action="store_true", help="Validate, discover, and generate idempotent non-destructive sync plan")
    parser.add_argument("--publish", action="store_true", help="Execute gated remote Meta Catalog publish (fails closed if any gate fails)")
    parser.add_argument("--probe-images", action="store_true", help="Probe live HTTPS image_link URLs via HTTP HEAD")
    parser.add_argument("--env-file", default=str(BACKEND_DIR / ".env"), help="Env file path")
    parser.add_argument("--output-dir", default=str(ROOT_DIR / "integrations" / "meta_catalog"), help="Catalog output directory")
    parser.add_argument("--catalog-id", default=None, help="Explicit Meta Catalog ID override")
    args = parser.parse_args()

    out_dir = Path(args.output_dir)
    images_dir = out_dir / "images"
    products = build_catalog_products()

    if args.generate_images:
        generate_svg_and_qa_assets(images_dir, products)
        render_res = render_png_assets(ROOT_DIR, images_dir, products)
        print("IMAGES_GENERATED:", json.dumps(render_res, indent=2))
        if not render_res.get("rendered"):
            return 1

    env_path = Path(args.env_file) if args.env_file else None
    settings = Settings(_env_file=env_path if (env_path and env_path.exists()) else None)
    policy = evaluate_meta_commerce_policy()

    if args.validate or args.generate_images:
        validation = validate_catalog_records(
            products,
            repo_root=ROOT_DIR,
            probe_remote_images=args.probe_images,
        )
        artifacts = write_catalog_feed_artifacts(
            out_dir,
            products,
            validation_report=validation,
            policy_assessment=policy.to_dict(),
        )
        print(
            "CATALOG_VALIDATED:",
            json.dumps(
                {
                    "valid_local_catalog": validation["valid_local_catalog"],
                    "item_count": validation["item_count"],
                    "hosted_image_urls_verified": validation["hosted_image_urls_verified"],
                    "issues": validation["issues"],
                    "artifacts": {k: str(v) for k, v in artifacts.items()},
                },
                indent=2,
            ),
        )
        if not validation["valid_local_catalog"]:
            return 1

    if args.discover:
        disc = discover_meta_commerce_assets(settings)
        print("META_DISCOVERY:", json.dumps(disc, indent=2))

    if args.dry_run or args.publish:
        client = MetaCatalogSyncClient(settings, repo_root=ROOT_DIR)
        res = client.sync_catalog(
            publish=args.publish,
            catalog_id=args.catalog_id,
            probe_remote_images=args.probe_images,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        if args.publish and not res.get("publish_permitted"):
            return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
