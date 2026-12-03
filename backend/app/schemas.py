from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    username: str
    role: str
    is_active: bool
    must_change_password: bool
    created_at: datetime


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        value = value.strip()
        if not value.replace("_", "").isalnum():
            raise ValueError("用户名只能包含中文、字母、数字和下划线")
        return value


class LoginRequest(BaseModel):
    username: str
    password: str


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class KnowledgeBaseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=1000)
    category: str = Field(default="未分类", max_length=100)


class KnowledgeBaseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    category: str | None = Field(default=None, max_length=100)


class KnowledgeBasePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str
    category: str
    revision: int
    created_at: datetime
    updated_at: datetime
    document_count: int = 0
    chunk_count: int = 0


class DocumentPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    knowledge_base_id: str
    title: str
    original_filename: str
    status: str
    is_active: bool
    version: int
    error_message: str
    chunk_count: int
    embedding_model: str
    created_at: datetime
    updated_at: datetime


class IndexJobPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    status: str
    progress: int
    attempts: int
    error_message: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=160)
    knowledge_base_id: str | None = None


class ConversationUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    knowledge_base_id: str | None = None


class ConversationPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    knowledge_base_id: str | None
    summary: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0
    last_message: str = ""


class Citation(BaseModel):
    index: int
    chunk_id: str
    document_id: str
    knowledge_base_id: str
    document_title: str
    excerpt: str
    score: float
    page_number: int | None = None
    sheet_name: str = ""
    row_number: int | None = None


class MessagePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    role: str
    content: str
    citations: list[Citation] = []
    status: str
    created_at: datetime


class ChatRequest(BaseModel):
    conversation_id: str | None = None
    question: str = Field(min_length=1, max_length=4000)
    knowledge_base_id: str | None = None


class FeedbackRequest(BaseModel):
    message_id: str
    rating: Literal["up", "down"]
    comment: str = Field(default="", max_length=1000)


class UserStatusUpdate(BaseModel):
    is_active: bool


class ProviderStatus(BaseModel):
    mode: str
    configured: bool
    chat_model: str
    embedding_model: str
    rerank_model: str
    message: str


class AdminStats(BaseModel):
    users: int
    active_users: int
    knowledge_bases: int
    active_documents: int
    processing_documents: int
    conversations: int
    messages: int
    questions_today: int
    tokens_today: int
    positive_feedback: int
    negative_feedback: int
    provider: ProviderStatus
