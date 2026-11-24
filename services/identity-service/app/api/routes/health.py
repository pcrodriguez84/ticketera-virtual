from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(tags=["Technical"])


class HealthResponse(BaseModel):
    status: str


@router.get("/health", response_model=HealthResponse, summary="Process liveness")
def health() -> HealthResponse:
    return HealthResponse(status="ok")
