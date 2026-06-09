from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class SettingsPublic(BaseModel):
    """Settings returned to the frontend. Raw keys are never exposed — only a flag and a 4-character hint."""
    model_config = ConfigDict(from_attributes=True)

    llm_provider: Optional[str] = None

    gemini_api_key_set: bool = False
    groq_api_key_set: bool = False

    gemini_api_key_hint: Optional[str] = None
    groq_api_key_hint: Optional[str] = None


class SettingsUpdate(BaseModel):
    """Partial update; see settings_service.update_settings."""
    llm_provider: Optional[str] = None
    gemini_api_key: Optional[str] = Field(default=None, max_length=512)
    groq_api_key: Optional[str] = Field(default=None, max_length=512)
