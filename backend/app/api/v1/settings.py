from fastapi import APIRouter, HTTPException, status

from app.api.v1.dependencies import CurrentUser, SessionDep
from app.schemas import SettingsPublic, SettingsUpdate
from app.service import llm_service, settings_service

router = APIRouter(prefix="/settings", tags=["settings"])


def _to_public(settings) -> SettingsPublic:
    """Mask keys: the frontend only sees a flag and the last 4 characters."""
    return SettingsPublic(
        llm_provider=settings.llm_provider,
        gemini_api_key_set=bool(settings.gemini_api_key),
        groq_api_key_set=bool(settings.groq_api_key),
        gemini_api_key_hint=settings_service.mask_hint(settings.gemini_api_key),
        groq_api_key_hint=settings_service.mask_hint(settings.groq_api_key),
    )


@router.get("", response_model=SettingsPublic)
async def get_settings(session: SessionDep, user: CurrentUser) -> SettingsPublic:
    settings = await settings_service.get_or_create_settings(session, user.id)
    await session.commit()
    return _to_public(settings)


@router.put("", response_model=SettingsPublic)
async def update_settings(
    payload: SettingsUpdate,
    session: SessionDep,
    user: CurrentUser,
) -> SettingsPublic:
    settings = await settings_service.get_or_create_settings(session, user.id)
    try:
        await settings_service.update_settings(
            session,
            settings,
            updates=payload.model_dump(exclude_unset=False),
            provided_fields=payload.model_fields_set,
        )
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(e))
    await session.commit()
    # New keys may unlock providers — drop the cached model lists so the
    # next /chats/providers call fetches them fresh.
    llm_service.invalidate_models_cache()
    return _to_public(settings)
