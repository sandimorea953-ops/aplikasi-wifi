import os
from pathlib import Path
import sys

backend = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(backend))
os.environ["BICONNECT_VAULT_DB_PATH"] = str(backend.parent / ".private" / "sandbox_test_vault.sqlite")

import uvicorn

if __name__ == "__main__":
    uvicorn.run("app.main:app", host="127.0.0.1", port=8792, log_level="info")
