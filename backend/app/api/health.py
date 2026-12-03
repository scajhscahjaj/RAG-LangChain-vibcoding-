from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..database import get_db
from ..services.ai import build_ai_provider


router = APIRouter(prefix="/health", tags=["健康检查"])


@router.get("/live")
def live():
    return {"status": "ok"}


@router.get("/ready")
async def ready(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    provider = build_ai_provider()
    provider_status = await provider.health()
    return {
        "status": "ok",
        "database": "ok",
        "provider": provider_status,
    }
