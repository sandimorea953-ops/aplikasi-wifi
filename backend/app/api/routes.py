from fastapi import APIRouter
from pydantic import BaseModel

from app.domain.packages import PACKAGES, InternetPackage

router = APIRouter()


class HealthResponse(BaseModel):
    status: str


@router.get("/health", response_model=HealthResponse, tags=["health"])
def health() -> HealthResponse:
    """Process liveness only; does not check external dependencies."""
    return HealthResponse(status="ok")


@router.get("/packages", response_model=list[InternetPackage], tags=["packages"])
def list_packages() -> tuple[InternetPackage, ...]:
    return PACKAGES
