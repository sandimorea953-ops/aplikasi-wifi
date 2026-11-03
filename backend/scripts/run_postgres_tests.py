"""Run all tests, requiring a configured PostgreSQL development database."""

import os
from pathlib import Path
import sys
import unittest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.core.config import get_settings
from sqlalchemy.engine import make_url


def main() -> int:
    settings = get_settings()
    url = os.getenv("BICONNECT_TEST_POSTGRES_URL")
    if url is None and settings.database_url is not None:
        url = settings.database_url.get_secret_value()
    if not url or settings.environment == "production":
        print("A non-production PostgreSQL test configuration is required.")
        return 1
    try:
        parsed = make_url(url)
        if parsed.drivername != "postgresql+psycopg":
            raise ValueError()
    except Exception:
        print("Use a PostgreSQL URL with the psycopg driver; URL omitted.")
        return 1
    os.environ["BICONNECT_TEST_POSTGRES_URL"] = url
    suite = unittest.defaultTestLoader.discover(str(BACKEND / "tests"))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() and not result.skipped else 1


if __name__ == "__main__":
    raise SystemExit(main())
