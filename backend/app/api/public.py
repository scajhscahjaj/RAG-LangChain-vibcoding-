from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Chunk, Document, KnowledgeBase, User
from ..schemas import KnowledgeBasePublic
from ..security import get_current_user


router = APIRouter(tags=["公共"])


@router.get("/knowledge-bases", response_model=list[KnowledgeBasePublic])
def list_available_knowledge_bases(
    _user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    items = db.scalars(select(KnowledgeBase).order_by(KnowledgeBase.category, KnowledgeBase.name)).all()
    output: list[KnowledgeBasePublic] = []
    for kb in items:
        document_count = db.scalar(
            select(func.count(Document.id)).where(
                Document.knowledge_base_id == kb.id, Document.is_active.is_(True)
            )
        ) or 0
        chunk_count = db.scalar(
            select(func.count(Chunk.id)).where(Chunk.knowledge_base_id == kb.id)
        ) or 0
        output.append(
            KnowledgeBasePublic(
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
        )
    return output
