"""Root v1 router. Aggregates sub-routers under the /api/v1 prefix."""
from fastapi import APIRouter

from app.api.v1 import auth, chats, settings

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(chats.router)
api_router.include_router(settings.router)

__all__ = ["api_router"]
