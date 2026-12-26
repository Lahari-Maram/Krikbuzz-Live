from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health")
def health_check() -> dict[str, str]:
    """Exact health contract required by the hackathon specification."""
    return {"status": "ok"}
