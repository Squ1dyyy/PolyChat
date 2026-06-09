"""User settings service — API keys and default LLM provider selection."""
import uuid
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.repository import chat_repository
from enums.llm_enum import LLMProvider
from models.items import SettingsUser

API_KEY_FIELDS = (
    "gemini_api_key",
    "groq_api_key",
)


async def get_or_create_settings(
    session: AsyncSession, user_id: uuid.UUID
) -> SettingsUser:
    settings = await chat_repository.get_user_settings(session, user_id)
    if settings is None:
        settings = SettingsUser(user_id=user_id)
        await chat_repository.add_user_settings(session, settings)
    return settings


def mask_hint(value: Optional[str]) -> Optional[str]:
    """Return the last 4 characters as ••••abcd; cannot be reversed."""
    if not value:
        return None
    tail = value[-4:] if len(value) >= 4 else value
    return f"••••{tail}"


def validate_provider(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    if value == "":
        return None
    try:
        return LLMProvider(value).value
    except ValueError:
        raise ValueError(f"Unknown LLM provider: {value}")


async def update_settings(
    session: AsyncSession,
    settings: SettingsUser,
    updates: dict,
    provided_fields: set[str],
) -> SettingsUser:
    """Partial update. An empty string clears the corresponding key (stored as NULL)."""
    if "llm_provider" in provided_fields:
        settings.llm_provider = validate_provider(updates.get("llm_provider"))

    for field in API_KEY_FIELDS:
        if field not in provided_fields:
            continue
        raw = updates.get(field)
        cleaned = raw.strip() if isinstance(raw, str) else None
        setattr(settings, field, cleaned or None)

    await session.flush()
    return settings
