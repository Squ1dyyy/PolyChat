from datetime import datetime
import uuid
from typing import List, Optional
from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, Table, Column, String, DateTime
from sqlalchemy.orm import Mapped, mapped_column, relationship
from pgvector.sqlalchemy import Vector

from config import config
from models.base import Base

EMB_DIM = config.EMBEDDING_DIM

user_chats = Table(
	"user_chats",
	Base.metadata,
	Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
	Column("chat_id", ForeignKey("chats.id", ondelete="CASCADE"), primary_key=True),
)


class User(Base):
	__tablename__ = "users"

	id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
	login: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
	password_hash: Mapped[str] = mapped_column(Text, nullable=False)

	chats: Mapped[List["Chat"]] = relationship(
		secondary=user_chats, back_populates="users"
	)
	messages: Mapped[List["Message"]] = relationship(back_populates="sender")
	settings: Mapped[Optional["SettingsUser"]] = relationship(back_populates="user", uselist=False)


class SettingsUser(Base):
	__tablename__ = "settings_users"

	id: Mapped[int] = mapped_column(primary_key=True)
	user_id: Mapped[uuid.UUID] = mapped_column(
		ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
	)
	gemini_api_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
	groq_api_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
	llm_provider: Mapped[Optional[str]] = mapped_column(String, nullable=True)

	user: Mapped["User"] = relationship(back_populates="settings")


class AIAssistant(Base):
	__tablename__ = "ai_assistants"

	id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
	model_name: Mapped[str] = mapped_column(String(50), nullable=False)
	system_prompt: Mapped[str] = mapped_column(Text, nullable=False)

	chats: Mapped[List["Chat"]] = relationship(back_populates="ai_assistant")


class Chat(Base):
	__tablename__ = "chats"

	id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
	title: Mapped[str] = mapped_column(String(200), nullable=False, default="untitled")
	title_embedding: Mapped[Optional[Vector]] = mapped_column(Vector(EMB_DIM), nullable=True)
	created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
	ai_assistant_id: Mapped[Optional[uuid.UUID]] = mapped_column(
		ForeignKey("ai_assistants.id", ondelete="SET NULL"), nullable=True
	)

	users: Mapped[List["User"]] = relationship(
		secondary=user_chats, back_populates="chats"
	)
	ai_assistant: Mapped[Optional["AIAssistant"]] = relationship(back_populates="chats")
	messages: Mapped[List["Message"]] = relationship(back_populates="chat", cascade="all, delete-orphan")


class Message(Base):
	__tablename__ = "messages"
	__table_args__ = (
		CheckConstraint(
			"(role = 'user'      AND sender_id IS NOT NULL AND ai_assistant_id IS NULL)"
			" OR "
			"(role = 'assistant' AND sender_id IS NULL)"
			" OR "
			"(role = 'system'    AND sender_id IS NULL AND ai_assistant_id IS NULL)",
			name="ck_messages_sender_by_role",
		),
		CheckConstraint(
			"role IN ('user', 'assistant', 'system')",
			name="ck_messages_role",
		),
		Index("ix_messages_chat_created", "chat_id", "created_at"),
	)

	id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
	chat_id: Mapped[uuid.UUID] = mapped_column(
		ForeignKey("chats.id", ondelete="CASCADE"), nullable=False
	)
	role: Mapped[str] = mapped_column(String(16), nullable=False)
	sender_id: Mapped[Optional[uuid.UUID]] = mapped_column(
		ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
	)
	ai_assistant_id: Mapped[Optional[uuid.UUID]] = mapped_column(
		ForeignKey("ai_assistants.id", ondelete="SET NULL"), nullable=True
	)
	text: Mapped[str] = mapped_column(Text, nullable=False)
	created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

	embedding: Mapped[Optional[Vector]] = mapped_column(Vector(EMB_DIM), nullable=True)

	chat: Mapped["Chat"] = relationship(back_populates="messages")
	sender: Mapped[Optional["User"]] = relationship(back_populates="messages")
	ai_assistant: Mapped[Optional["AIAssistant"]] = relationship()
