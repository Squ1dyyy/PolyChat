import uuid
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class ChatCreate(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    ai_assistant_id: Optional[uuid.UUID] = None


class ChatUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class ChatPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    created_at: datetime
    ai_assistant_id: Optional[uuid.UUID]


class LLMProviderInfo(BaseModel):
    id: str
    label: str
    models: List[str]


class MessageCreate(BaseModel):
    text: str = Field(min_length=1)


class MessagePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    chat_id: uuid.UUID
    role: str
    sender_id: Optional[uuid.UUID]
    ai_assistant_id: Optional[uuid.UUID]
    text: str
    created_at: datetime


class ChatWithMessages(ChatPublic):
    messages: List[MessagePublic] = []


class ChatSearchHit(ChatPublic):
    score: float
    snippet: str
    snippet_role: str
