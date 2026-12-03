from __future__ import annotations

import json
import shutil
from datetime import datetime, time
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import (
    AuditLog,
    Chunk,
    Conversation,
    Document,
    Feedback,
    IndexJob,
    KnowledgeBase,
    Message,
    UsageRecord,
    User,
    utcnow,
)
from ..schemas import (
    AdminStats,
    DocumentPublic,
    IndexJobPublic,
    KnowledgeBaseCreate,
    KnowledgeBasePublic,
    KnowledgeBaseUpdate,
    ProviderStatus,
    UserPublic,
    UserStatusUpdate,
)
from ..security import require_admin, sanitize_filename, token_digest
from ..services.ai import AIProvider
from ..services.audit import write_audit
from ..services.documents import SUPPORTED_EXTENSIONS
from ..services.vector_store import VectorStore


router = APIRouter(prefix="/admin", tags=["管理员"])
settings = get_settings()


def _kb_response(db: Session, kb: KnowledgeBase) -> KnowledgeBasePublic:
    document_count = db.scalar(
        select(func.count(Document.id)).where(
            Document.knowledge_base_id == kb.id, Document.is_active.is_(True)
        )
    ) or 0
    chunk_count = db.scalar(
        select(func.count(Chunk.id)).where(Chunk.knowledge_base_id == kb.id)
    ) or 0
    return KnowledgeBasePublic(
        id=kb.id,
        name=kb.name,
        description=kb.description,
        category=kb.category,
        revision=kb.revision,
        created_at=kb.created_at,
        updated_at=kb.updated_at,
        document_count=document_count,
        chunk_count=chunk_count,
    )


@router.get("/knowledge-bases", response_model=list[KnowledgeBasePublic])
def list_knowledge_bases(
    _admin: User = Depends(require_admin), db: Session = Depends(get_db)
):
    items = db.scalars(select(KnowledgeBase).order_by(KnowledgeBase.created_at.desc())).all()
    return [_kb_response(db, item) for item in items]


@router.post("/knowledge-bases", response_model=KnowledgeBasePublic, status_code=201)
def create_knowledge_base(
    payload: KnowledgeBaseCreate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if db.scalar(select(KnowledgeBase).where(KnowledgeBase.name == payload.name)):
        raise HTTPException(status_code=409, detail="知识库名称已存在")
    kb = KnowledgeBase(
        name=payload.name.strip(),
        description=payload.description.strip(),
        category=payload.category.strip() or "未分类",
        created_by=admin.id,
    )
    db.add(kb)
    db.flush()
    write_audit(
        db,
        action="kb.create",
        user_id=admin.id,
        entity_type="knowledge_base",
        entity_id=kb.id,
        detail={"name": kb.name},
        ip_address=request.client.host if request.client else "",
    )
    db.commit()
    db.refresh(kb)
    return _kb_response(db, kb)


@router.patch("/knowledge-bases/{kb_id}", response_model=KnowledgeBasePublic)
def update_knowledge_base(
    kb_id: str,
    payload: KnowledgeBaseUpdate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    kb = db.get(KnowledgeBase, kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail="知识库不存在")
    if payload.name and payload.name != kb.name:
        if db.scalar(select(KnowledgeBase).where(KnowledgeBase.name == payload.name)):
            raise HTTPException(status_code=409, detail="知识库名称已存在")
        kb.name = payload.name.strip()
    if payload.description is not None:
        kb.description = payload.description.strip()
    if payload.category is not None:
        kb.category = payload.category.strip() or "未分类"
    kb.revision += 1
    write_audit(
        db,
        action="kb.update",
        user_id=admin.id,
        entity_type="knowledge_base",
        entity_id=kb.id,
        ip_address=request.client.host if request.client else "",
    )
    db.commit()
    db.refresh(kb)
    return _kb_response(db, kb)


@router.delete("/knowledge-bases/{kb_id}", status_code=204)
async def delete_knowledge_base(
    kb_id: str,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    from ..services.ai import build_ai_provider
    from ..services.vector_store import vector_store

    kb = db.get(KnowledgeBase, kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail="知识库不存在")
    write_audit(
        db,
        action="kb.delete",
        user_id=admin.id,
        entity_type="knowledge_base",
        entity_id=kb.id,
        detail={"name": kb.name},
        ip_address=request.client.host if request.client else "",
    )
    documents = list(
        db.scalars(select(Document).where(Document.knowledge_base_id == kb.id))
    )
    ai = build_ai_provider()
    for document in documents:
        try:
            await vector_store.delete_document(ai.embedding_signature, document.id)
        except Exception:
            pass
        db.execute(
            text(
                "DELETE FROM chunk_fts WHERE chunk_id IN "
                "(SELECT id FROM chunks WHERE document_id = :document_id)"
            ),
            {"document_id": document.id},
        )
        Path(document.stored_path).unlink(missing_ok=True)
    db.delete(kb)
    db.commit()
    return None


@router.get("/knowledge-bases/{kb_id}/documents", response_model=list[DocumentPublic])
def list_documents(
    kb_id: str,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if not db.get(KnowledgeBase, kb_id):
        raise HTTPException(status_code=404, detail="知识库不存在")
    return list(
        db.scalars(
            select(Document)
            .where(Document.knowledge_base_id == kb_id)
            .order_by(Document.created_at.desc())
        )
    )


@router.post(
    "/knowledge-bases/{kb_id}/documents",
    response_model=DocumentPublic,
    status_code=202,
)
async def upload_document(
    kb_id: str,
    request: Request,
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    kb = db.get(KnowledgeBase, kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail="知识库不存在")
    safe_name = sanitize_filename(file.filename or "document")
    suffix = Path(safe_name).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="仅支持 PDF、DOCX、TXT、Markdown、CSV 和 XLSX 文件",
        )
    target_dir = settings.uploads_path / kb_id
    target_dir.mkdir(parents=True, exist_ok=True)
    from ..models import new_id

    document_id = new_id()
    stored_path = target_dir / f"{document_id}{suffix}"
    max_bytes = settings.max_upload_mb * 1024 * 1024
    size = 0
    try:
        with stored_path.open("wb") as output:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"文件不能超过 {settings.max_upload_mb} MB",
                    )
                output.write(chunk)
    except Exception:
        stored_path.unlink(missing_ok=True)
        raise
    finally:
        await file.close()
    if size == 0:
        stored_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="上传文件为空")

    existing = list(
        db.scalars(
            select(Document).where(
                Document.knowledge_base_id == kb_id,
                Document.original_filename == safe_name,
                Document.is_active.is_(True),
            )
        )
    )
    supersedes = existing[0] if existing else None
    version = max((item.version for item in existing), default=0) + 1
    document = Document(
        id=document_id,
        knowledge_base_id=kb_id,
        title=(title or Path(safe_name).stem).strip()[:200],
        original_filename=safe_name,
        stored_path=str(stored_path),
        mime_type=file.content_type or "",
        status="queued",
        is_active=False,
        version=version,
        supersedes_id=supersedes.id if supersedes else None,
    )
    db.add(document)
    db.flush()
    db.add(IndexJob(document_id=document.id, status="queued"))
    write_audit(
        db,
        action="document.upload",
        user_id=admin.id,
        entity_type="document",
        entity_id=document.id,
        detail={"filename": safe_name, "size": size, "kb_id": kb_id},
        ip_address=request.client.host if request.client else "",
    )
    db.commit()
    db.refresh(document)
    return document


@router.post("/documents/{document_id}/reindex", response_model=IndexJobPublic, status_code=202)
def reindex_document(
    document_id: str,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    document = db.get(Document, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="文档不存在")
    active_job = db.scalar(
        select(IndexJob).where(
            IndexJob.document_id == document_id,
            IndexJob.status.in_(("queued", "running")),
        )
    )
    if active_job:
        return active_job
    document.status = "queued"
    job = IndexJob(document_id=document.id, status="queued")
    db.add(job)
    write_audit(
        db,
        action="document.reindex",
        user_id=admin.id,
        entity_type="document",
        entity_id=document.id,
        ip_address=request.client.host if request.client else "",
    )
    db.commit()
    db.refresh(job)
    return job


@router.get("/index-jobs", response_model=list[IndexJobPublic])
def list_index_jobs(
    _admin: User = Depends(require_admin), db: Session = Depends(get_db)
):
    return list(
        db.scalars(select(IndexJob).order_by(IndexJob.created_at.desc()).limit(100))
    )


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(
    document_id: str,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    from ..services.ai import build_ai_provider
    from ..services.vector_store import vector_store

    document = db.get(Document, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="文档不存在")
    chunk_ids = list(
        db.scalars(select(Chunk.id).where(Chunk.document_id == document.id))
    )
    ai = build_ai_provider()
    try:
        await vector_store.delete_document(ai.embedding_signature, document.id)
    except Exception:
        pass
    for chunk_id in chunk_ids:
        db.execute(
            text("DELETE FROM chunk_fts WHERE chunk_id = :chunk_id"),
            {"chunk_id": chunk_id},
        )
    kb = db.get(KnowledgeBase, document.knowledge_base_id)
    if kb:
        kb.revision += 1
    stored_path = Path(document.stored_path)
    write_audit(
        db,
        action="document.delete",
        user_id=admin.id,
        entity_type="document",
        entity_id=document.id,
        detail={"filename": document.original_filename},
        ip_address=request.client.host if request.client else "",
    )
    db.delete(document)
    db.commit()
    stored_path.unlink(missing_ok=True)
    return None


@router.get("/users", response_model=list[UserPublic])
def list_users(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return list(db.scalars(select(User).order_by(User.created_at.desc())))


@router.patch("/users/{user_id}/status", response_model=UserPublic)
def update_user_status(
    user_id: str,
    payload: UserStatusUpdate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")
    if user.role == "admin":
        raise HTTPException(status_code=400, detail="不能停用管理员账号")
    user.is_active = payload.is_active
    if not payload.is_active:
        from ..models import AuthSession

        db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    write_audit(
        db,
        action="user.status_update",
        user_id=admin.id,
        entity_type="user",
        entity_id=user.id,
        detail={"is_active": payload.is_active},
        ip_address=request.client.host if request.client else "",
    )
    db.commit()
    db.refresh(user)
    return user


@router.get("/stats", response_model=AdminStats)
async def stats(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    from ..services.ai import build_ai_provider

    today = datetime.combine(datetime.now().date(), time.min)
    provider = build_ai_provider()
    provider_health = await provider.health()
    questions_today = db.scalar(
        select(func.count(Message.id)).where(
            Message.role == "user", Message.created_at >= today
        )
    ) or 0
    usage_today = db.scalars(
        select(UsageRecord).where(UsageRecord.created_at >= today)
    ).all()
    return AdminStats(
        users=db.scalar(select(func.count(User.id))) or 0,
        active_users=db.scalar(
            select(func.count(User.id)).where(User.is_active.is_(True))
        ) or 0,
        knowledge_bases=db.scalar(select(func.count(KnowledgeBase.id))) or 0,
        active_documents=db.scalar(
            select(func.count(Document.id)).where(Document.is_active.is_(True))
        ) or 0,
        processing_documents=db.scalar(
            select(func.count(Document.id)).where(
                Document.status.in_(("queued", "processing"))
            )
        ) or 0,
        conversations=db.scalar(select(func.count(Conversation.id))) or 0,
        messages=db.scalar(select(func.count(Message.id))) or 0,
        questions_today=questions_today,
        tokens_today=sum(item.input_tokens + item.output_tokens for item in usage_today),
        positive_feedback=db.scalar(
            select(func.count(Feedback.id)).where(Feedback.rating == "up")
        ) or 0,
        negative_feedback=db.scalar(
            select(func.count(Feedback.id)).where(Feedback.rating == "down")
        ) or 0,
        provider=ProviderStatus(**provider_health),
    )


@router.get("/audit-logs")
def audit_logs(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
    limit: int = 100,
):
    rows = list(
        db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(min(limit, 500)))
    )
    return [
        {
            "id": row.id,
            "user_id": row.user_id,
            "action": row.action,
            "entity_type": row.entity_type,
            "entity_id": row.entity_id,
            "detail": json.loads(row.detail_json or "{}"),
            "ip_address": row.ip_address,
            "created_at": row.created_at,
        }
        for row in rows
    ]


@router.get("/feedback-summary")
def feedback_summary(
    _admin: User = Depends(require_admin), db: Session = Depends(get_db)
):
    rows = db.execute(
        select(Feedback.rating, func.count(Feedback.id)).group_by(Feedback.rating)
    ).all()
    return {rating: count for rating, count in rows}
