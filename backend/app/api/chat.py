from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from datetime import datetime, time

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import SessionLocal, get_db
from ..models import (
    Chunk,
    Conversation,
    Document,
    KnowledgeBase,
    Message,
    UsageRecord,
    User,
    utcnow,
)
from ..schemas import ChatRequest, Citation
from ..security import check_rate_limit, get_current_user_with_csrf
from ..services.ai import AIProvider, build_ai_provider
from ..services.rag import retrieve_chunks, to_answer_contexts
from ..services.system_info import (
    build_system_info_reply,
    detect_system_info_request,
    split_system_reply,
)
from ..services.vector_store import VectorStore


router = APIRouter(tags=["问答"])
settings = get_settings()
logger = logging.getLogger(__name__)


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _daily_usage(db: Session, user_id: str) -> tuple[int, int]:
    today = datetime.combine(datetime.now().date(), time.min)
    records = db.scalars(
        select(UsageRecord).where(
            UsageRecord.user_id == user_id, UsageRecord.created_at >= today
        )
    ).all()
    requests = sum(item.request_count for item in records if item.kind == "chat")
    tokens = sum(item.input_tokens + item.output_tokens for item in records)
    return requests, tokens


@router.post("/chat/stream")
async def chat_stream(
    payload: ChatRequest,
    user: User = Depends(get_current_user_with_csrf),
    db: Session = Depends(get_db),
):
    check_rate_limit(user, settings.user_requests_per_minute, "chat")
    request_count, token_count = _daily_usage(db, user.id)
    if request_count >= settings.daily_chat_requests:
        raise HTTPException(status_code=429, detail="今日问答次数已达上限")
    if token_count >= user.daily_token_budget:
        raise HTTPException(status_code=429, detail="今日 token 额度已用完")
    if payload.knowledge_base_id and not db.get(KnowledgeBase, payload.knowledge_base_id):
        raise HTTPException(status_code=400, detail="知识库不存在")

    conversation: Conversation | None = None
    if payload.conversation_id:
        conversation = db.get(Conversation, payload.conversation_id)
        if not conversation or conversation.user_id != user.id:
            raise HTTPException(status_code=404, detail="会话不存在")
        knowledge_base_id = conversation.knowledge_base_id
        if payload.knowledge_base_id is not None:
            knowledge_base_id = payload.knowledge_base_id
            conversation.knowledge_base_id = knowledge_base_id
    else:
        knowledge_base_id = payload.knowledge_base_id
        conversation = Conversation(
            user_id=user.id,
            title=payload.question.strip()[:36] or "新会话",
            knowledge_base_id=knowledge_base_id,
        )
        db.add(conversation)
        db.flush()

    user_message = Message(
        conversation_id=conversation.id,
        role="user",
        content=payload.question.strip(),
        status="complete",
    )
    db.add(user_message)
    conversation.updated_at = utcnow()
    db.commit()

    conversation_id = conversation.id
    user_id = user.id
    question = payload.question.strip()

    async def generate() -> AsyncIterator[str]:
        ai = build_ai_provider()
        vector = VectorStore()
        answer_content = ""
        assistant_message_id: str | None = None
        try:
            with SessionLocal() as stream_db:
                conversation_row = stream_db.get(Conversation, conversation_id)
                if not conversation_row:
                    yield sse("error", {"message": "会话已被删除"})
                    return
                history_rows = list(
                    stream_db.scalars(
                        select(Message)
                        .where(
                            Message.conversation_id == conversation_id,
                            Message.id != user_message.id,
                        )
                        .order_by(Message.created_at.desc())
                        .limit(6)
                    )
                )
                history_rows.reverse()
                recent = [
                    (item.role, item.content)
                    for item in history_rows
                    if item.status == "complete"
                ]
                system_info_kind = detect_system_info_request(question)
                if system_info_kind:
                    yield sse("status", {"message": "正在读取系统信息"})
                    kb_count = stream_db.scalar(
                        select(func.count(KnowledgeBase.id))
                    ) or 0
                    document_count = stream_db.scalar(
                        select(func.count(Document.id)).where(
                            Document.is_active.is_(True)
                        )
                    ) or 0
                    chunk_count = stream_db.scalar(
                        select(func.count(Chunk.id))
                    ) or 0
                    answer = build_system_info_reply(
                        system_info_kind,
                        ai=ai,
                        settings=settings,
                        knowledge_base_count=kb_count,
                        active_document_count=document_count,
                        chunk_count=chunk_count,
                    )
                    yield sse("citations", {"items": []})
                    for token in split_system_reply(answer):
                        yield sse("token", {"content": token})
                    assistant = Message(
                        conversation_id=conversation_id,
                        role="assistant",
                        content=answer,
                        citations_json="[]",
                        usage_json=json.dumps(
                            {
                                "model": "system-info",
                                "input_tokens": 0,
                                "output_tokens": 0,
                            }
                        ),
                        status="complete",
                    )
                    stream_db.add(assistant)
                    stream_db.flush()
                    assistant_message_id = assistant.id
                    stream_db.commit()
                    yield sse(
                        "done",
                        {
                            "message_id": assistant.id,
                            "conversation_id": conversation_id,
                            "usage": {"input_tokens": 0, "output_tokens": 0},
                        },
                    )
                    return
                yield sse("status", {"message": "正在理解问题并检索知识库"})
                rewritten = await ai.rewrite_query(question, recent)
                yield sse("status", {"message": "正在执行混合检索和重排序"})
                chunks = await retrieve_chunks(
                    stream_db,
                    query=rewritten,
                    knowledge_base_id=conversation_row.knowledge_base_id,
                    ai=ai,
                    vector=vector,
                    top_k=settings.retrieval_top_k,
                    rerank_top_n=settings.rerank_top_n,
                    score_threshold=settings.rerank_score_threshold,
                )
                citations = [
                    Citation(
                        index=index,
                        chunk_id=item.chunk_id,
                        document_id=item.document_id,
                        knowledge_base_id=item.knowledge_base_id,
                        document_title=item.document_title,
                        excerpt=item.text[:500],
                        score=item.score,
                        page_number=item.page_number,
                        sheet_name=item.sheet_name,
                        row_number=item.row_number,
                    )
                    for index, item in enumerate(chunks, start=1)
                ]
                yield sse(
                    "citations",
                    {"items": [item.model_dump(mode="json") for item in citations]},
                )
                yield sse("status", {"message": "正在生成回答"})
                async for token in ai.stream_answer(
                    question,
                    to_answer_contexts(chunks),
                    recent,
                    conversation_row.summary,
                ):
                    answer_content += token
                    yield sse("token", {"content": token})
                if not answer_content.strip():
                    answer_content = "知识库中未找到相关信息。"
                estimated_input = (
                    len(question)
                    + sum(len(item.text) for item in chunks)
                    + sum(len(content) for _, content in recent)
                ) // 4
                estimated_output = max(1, len(answer_content) // 4)
                assistant = Message(
                    conversation_id=conversation_id,
                    role="assistant",
                    content=answer_content,
                    citations_json=json.dumps(
                        [item.model_dump(mode="json") for item in citations],
                        ensure_ascii=False,
                    ),
                    usage_json=json.dumps(
                        {
                            "model": ai.chat_model,
                            "input_tokens": estimated_input,
                            "output_tokens": estimated_output,
                        }
                    ),
                    status="complete",
                )
                stream_db.add(assistant)
                stream_db.add(
                    UsageRecord(
                        user_id=user_id,
                        kind="chat",
                        model=ai.chat_model,
                        input_tokens=estimated_input,
                        output_tokens=estimated_output,
                    )
                )
                stream_db.flush()
                assistant_message_id = assistant.id
                stream_db.commit()
                yield sse(
                    "done",
                    {
                        "message_id": assistant.id,
                        "conversation_id": conversation_id,
                        "usage": {
                            "input_tokens": estimated_input,
                            "output_tokens": estimated_output,
                        },
                    },
                )
                total_messages = stream_db.scalar(
                    select(func.count(Message.id)).where(
                        Message.conversation_id == conversation_id
                    )
                ) or 0
                if total_messages >= 12:
                    summary_rows = list(
                        stream_db.scalars(
                            select(Message)
                            .where(Message.conversation_id == conversation_id)
                            .order_by(Message.created_at.desc())
                            .limit(12)
                        )
                    )
                    summary_rows.reverse()
                    summary = await ai.summarize(
                        conversation_row.summary,
                        [(item.role, item.content) for item in summary_rows],
                    )
                    conversation_row.summary = summary
                    stream_db.commit()
        except asyncio.CancelledError:
            if assistant_message_id:
                logger.info("Client disconnected after answer commit")
            raise
        except Exception as exc:
            logger.exception("Chat generation failed")
            message = str(exc) if isinstance(exc, RuntimeError) else "回答生成失败，请稍后重试"
            yield sse("error", {"message": message[:500]})

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
