from fastapi import APIRouter, Request

from app.config import APP_NAME, APP_VERSION

router = APIRouter()


@router.get("/health")
def health(request: Request) -> dict:
    settings = request.app.state.settings
    database = request.app.state.db
    return {
        "app": APP_NAME,
        "version": APP_VERSION,
        "workspace": str(settings.root),
        "database": database.health(),
    }
