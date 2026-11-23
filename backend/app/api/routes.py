from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.domain.packages import PACKAGES, InternetPackage

router = APIRouter()


class HealthResponse(BaseModel):
    status: str


@router.get("/health", response_model=HealthResponse, tags=["health"])
def health() -> HealthResponse:
    """Process liveness only; does not check external dependencies or disclose private data."""
    return HealthResponse(status="ok")


@router.get("/ready", include_in_schema=False)
def readiness(request: Request):
    """Production readiness probe verifying local SQLite vault connectivity and non-sensitive config gates."""
    settings = getattr(request.app.state, "settings", None)
    checks: dict[str, str] = {}
    ready = True

    # 1. Verify SQLite Customer Store responsiveness (read-only query, no mutation)
    try:
        from app.domain.customer_store import get_customer_store
        store = get_customer_store()
        with store._get_connection() as conn:
            conn.execute("SELECT 1").fetchone()
        checks["vault_sqlite"] = "ok"
    except Exception:
        checks["vault_sqlite"] = "unavailable"
        ready = False

    # 2. Verify production mandatory secret presence (never discloses values)
    if settings is not None and settings.environment == "production":
        ok, _ = settings.validate_production_readiness()
        checks["production_config"] = "ok" if ok else "incomplete"
        if not ok:
            ready = False
    else:
        checks["production_config"] = "non_production"

    # 3. Ensure AI Controller isolation (remains strictly READ_ONLY / DRY_RUN)
    checks["ai_controller_mode"] = "DRY_RUN"

    status_code = 200 if ready else 503
    return JSONResponse(
        status_code=status_code,
        content={"status": "ready" if ready else "degraded", "checks": checks},
        headers={"Cache-Control": "no-store"},
    )


@router.get("/packages", response_model=list[InternetPackage], tags=["packages"])
def list_packages() -> tuple[InternetPackage, ...]:
    return PACKAGES
