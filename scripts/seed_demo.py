from __future__ import annotations

import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.config import get_settings  # noqa: E402
from app.database import SessionLocal, init_db  # noqa: E402
from app.models import Document, IndexJob, KnowledgeBase, User, new_id  # noqa: E402
from app.seed import seed_default_admin  # noqa: E402
from sqlalchemy import select  # noqa: E402


def main() -> None:
    settings = get_settings()
    init_db()
    sample_dir = PROJECT_ROOT / "samples" / "demo_knowledge"
    with SessionLocal() as db:
        seed_default_admin(db)
        admin = db.scalar(select(User).where(User.username == "admin"))
        if not admin:
            raise RuntimeError("管理员初始化失败")
        kb = db.scalar(select(KnowledgeBase).where(KnowledgeBase.name == "星环商品资料"))
        if not kb:
            kb = KnowledgeBase(
                name="星环商品资料",
                category="智能穿戴与影音",
                description="用于演示商品参数、型号对比、售后和充电说明。",
                created_by=admin.id,
            )
            db.add(kb)
            db.flush()
        target_dir = settings.uploads_path / kb.id
        target_dir.mkdir(parents=True, exist_ok=True)
        count = 0
        for source in sorted(sample_dir.iterdir()):
            if not source.is_file():
                continue
            exists = db.scalar(
                select(Document).where(
                    Document.knowledge_base_id == kb.id,
                    Document.original_filename == source.name,
                    Document.is_active.is_(True),
                )
            )
            pending = db.scalar(
                select(Document).where(
                    Document.knowledge_base_id == kb.id,
                    Document.original_filename == source.name,
                    Document.status.in_(("queued", "processing")),
                )
            )
            if exists or pending:
                continue
            failed = db.scalar(
                select(Document)
                .where(
                    Document.knowledge_base_id == kb.id,
                    Document.original_filename == source.name,
                    Document.status == "failed",
                )
                .order_by(Document.created_at.desc())
            )
            if failed:
                failed.status = "queued"
                failed.error_message = ""
                db.add(IndexJob(document_id=failed.id))
                count += 1
                continue
            document_id = new_id()
            target = target_dir / f"{document_id}{source.suffix}"
            shutil.copyfile(source, target)
            document = Document(
                id=document_id,
                knowledge_base_id=kb.id,
                title=source.stem,
                original_filename=source.name,
                stored_path=str(target),
                status="queued",
                is_active=False,
                version=1,
            )
            db.add(document)
            db.flush()
            db.add(IndexJob(document_id=document.id))
            count += 1
        db.commit()
    print(f"演示知识库准备完成，新增 {count} 份文档。")
    print("启动系统后，后台任务会自动建立百炼向量索引。")


if __name__ == "__main__":
    main()
