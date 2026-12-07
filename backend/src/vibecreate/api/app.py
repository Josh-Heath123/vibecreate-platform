"""FastAPI application factory."""

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from vibecreate import __version__
from vibecreate.api.settings import Settings


class Health(BaseModel):
    """Body of the health check response."""

    status: str
    version: str


router = APIRouter(prefix="/api/v1")


@router.get("/health")
def health() -> Health:
    """Report that the back end is running, with the package version."""
    return Health(status="ok", version=__version__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI application."""
    settings = settings or Settings()
    app = FastAPI(title="VibeCreate", version=__version__)
    app.state.settings = settings
    app.include_router(router)
    return app
