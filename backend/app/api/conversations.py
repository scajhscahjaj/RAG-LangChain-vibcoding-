from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Conversation, KnowledgeBase, Message, User
from ..schemas import (
    ConversationCreate,
    ConversationPublic,
    ConversationUpdate,
    FeedbackRequest,
    MessagePublic,
)
from ..security import get_current_user, get_current_user_with_csrf
from ..models import Feedback, utcnow
from ..services.audit import write_audit


router = APIRouter(tags=["会话"])


def _require_owned_conversation(db: Session, user: User, conversation_id: str) -> Conversation:
    conversation = db.get(Conversation, conversation_id)
    if not conversation or conversation.user_id != user.id:
        raise HTTPException(status_code=404, detail="会话不存在")
    return conversation


def _validate_kb(db: Session, knowledge_base_id: str | None) -> None:
    if knowledge_base_id and not db.get(KnowledgeBase, knowledge_base_id):
        raise HTTPException(status_code=400, detail="知识库不存在")


def _conversation_public(db: Session, conversation: Conversation) -> ConversationPublic:
    count = db.scalar(
        select(func.count(Message.id)).where(
            Message.conversation_id == conversation.id
        )
    ) or 0
    last = db.scalar(
        select(Message.content)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.desc())
        .limit(1)
    ) or ""
    return ConversationPublic(
        id=conversation.id,
        title=conversation.title,
        knowledge_base_id=conversation.knowledge_base_id,
        summary=conversation.summary,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        message_count=count,
        last_message=last[:120],
    )


@router.get("/conversations", response_model=list[ConversationPublic])
def list_conversations(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    items = db.scalars(
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .order_by(Conversation.updated_at.desc())
    ).all()
    return [_conversation_public(db, item) for item in items]


@router.post("/conversations", response_model=ConversationPublic, status_code=201)
def create_conversation(
    payload: ConversationCreate,
    user: User = Depends(get_current_user_with_csrf),
    db: Session = Depends(get_db),
):
    _validate_kb(db, payload.knowledge_base_id)
    conversation = Conversation(
        user_id=user.id,
        title=(payload.title or "新会话").strip() or "新会话",
        knowledge_base_id=payload.knowledge_base_id,
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return _conversation_public(db, conversation)


@router.patch("/conversations/{conversation_id}", response_model=ConversationPublic)
def update_conversation(
    conversation_id: str,
    payload: ConversationUpdate,
    user: User = Depends(get_current_user_with_csrf),
    db: Session = Depends(get_db),
):
    conversation = _require_owned_conversation(db, user, conversation_id)
    _validate_kb(db, payload.knowledge_base_id)
    conversation.title = payload.title.strip()
    conversation.knowledge_base_id = payload.knowledge_base_id
    db.commit()
    db.refresh(conversation)
    return _conversation_public(db, conversation)


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: str,
    user: User = Depends(get_current_user_with_csrf),
    db: Session = Depends(get_db),
):
    conversation = _require_owned_conversation(db, user, conversation_id)
    db.delete(conversation)
    db.commit()
    return None


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessagePublic])
def messages(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _require_owned_conversation(db, user, conversation_id)
    items = db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc())
    ).all()
    return [
        MessagePublic(
            id=item.id,
            role=item.role,
            content=item.content,
            citations=json.loads(item.citations_json or "[]"),
            status=item.status,
            created_at=item.created_at,
        )
        for item in items
    ]


@router.post("/feedback", status_code=201)
def submit_feedback(
    payload: FeedbackRequest,
    user: User = Depends(get_current_user_with_csrf),
    db: Session = Depends(get_db),
):
    message = db.get(Message, payload.message_id)
    if not message or message.role != "assistant":
        raise HTTPException(status_code=404, detail="回答不存在")
    conversation = db.get(Conversation, message.conversation_id)
    if not conversation or conversation.user_id != user.id:
        raise HTTPException(status_code=404, detail="回答不存在")
    existing = db.scalar(
        select(Feedback).where(
            Feedback.message_id == message.id, Feedback.user_id == user.id
        )
    )
    if existing:
        existing.rating = payload.rating
        existing.comment = payload.comment
        existing.created_at = utcnow()
        feedback = existing
    else:
        feedback = Feedback(
            message_id=message.id,
            user_id=user.id,
            rating=payload.rating,
            comment=payload.comment,
        )
        db.add(feedback)
    write_audit(
        db,
        action="answer.feedback",
        user_id=user.id,
        entity_type="message",
        entity_id=message.id,
        detail={"rating": payload.rating},
    )
    db.commit()
    return {"id": feedback.id, "rating": feedback.rating}
