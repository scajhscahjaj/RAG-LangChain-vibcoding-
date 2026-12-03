from __future__ import annotations

import asyncio
import logging
from datetime import datetime

from sqlalchemy import delete, select, text, update
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..database import SessionLocal
from ..models import Chunk, Document, IndexJob, KnowledgeBase, utcnow
from .ai import AIProvider
from .documents import ParsedChunk, split_document
from .vector_store import VectorStore


logger = logging.getLogger(__name__)


class IndexTaskRunner:
    def __init__(
        self,
        ai: AIProvider,
        vector: VectorStore,
        settings: Settings | None = None,
    ) -> None:
        self.ai = ai
        self.vector = vector
        self.settings = settings or get_settings()
        self._task: asyncio.Task | None = None
        self._stopping = asyncio.Event()

    async def start(self) -> None:
        self._reset_orphaned_jobs()
        if self.settings.app_env != "test":
            self._task = asyncio.create_task(self._loop(), name="index-task-runner")

    async def stop(self) -> None:
        self._stopping.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    def _reset_orphaned_jobs(self) -> None:
        with SessionLocal() as db:
            db.execute(
                update(IndexJob)
                .where(IndexJob.status == "running")
                .values(status="queued", error_message="服务重启，任务已重新排队")
            )
            db.commit()

    async def _loop(self) -> None:
        while not self._stopping.is_set():
            job_id = self._claim_next_job()
            if job_id:
                await self._process_job(job_id)
                continue
            try:
                await asyncio.wait_for(self._stopping.wait(), timeout=1.2)
            except asyncio.TimeoutError:
                pass

    def _claim_next_job(self) -> str | None:
        with SessionLocal() as db:
            job = db.scalar(
                select(IndexJob)
                .where(IndexJob.status == "queued")
                .order_by(IndexJob.created_at.asc())
                .limit(1)
            )
            if not job:
                return None
            job.status = "running"
            job.started_at = utcnow()
            job.attempts += 1
            job.progress = 5
            document = db.get(Document, job.document_id)
            if document:
                document.status = "processing"
                document.error_message = ""
            db.commit()
            return job.id

    async def _process_job(self, job_id: str) -> None:
        registered_vectors: list[str] = []
        try:
            with SessionLocal() as db:
                job = db.get(IndexJob, job_id)
                if not job:
                    return
                document = db.get(Document, job.document_id)
                if not document:
                    job.status = "failed"
                    job.error_message = "文档不存在"
                    job.finished_at = utcnow()
                    db.commit()
                    return
                if not db.get(KnowledgeBase, document.knowledge_base_id):
                    raise RuntimeError("所属知识库已被删除")
                document_path = document.stored_path

            chunks = await asyncio.to_thread(split_document, __import__("pathlib").Path(document_path))
            if not chunks:
                raise RuntimeError("文档中没有可索引的文字内容")
            self._set_progress(job_id, 25)
            embeddings: list[list[float]] = []
            batch_size = 10
            for start in range(0, len(chunks), batch_size):
                batch = chunks[start : start + batch_size]
                embeddings.extend(await self.ai.embed_texts([item.text for item in batch]))
                progress = 25 + int(50 * min(1.0, (start + len(batch)) / len(chunks)))
                self._set_progress(job_id, progress)
            if len(embeddings) != len(chunks):
                raise RuntimeError("向量数量与文档片段数量不一致")

            chunk_ids = [f"{job.document_id}:{item.chunk_index}" for item in chunks]
            registered_vectors.extend(chunk_ids)
            metadatas = [
                {
                    "document_id": job.document_id,
                    "knowledge_base_id": document.knowledge_base_id,
                    "chunk_index": item.chunk_index,
                    "embedding_signature": self.ai.embedding_signature,
                }
                for item in chunks
            ]
            await self.vector.delete_document(
                self.ai.embedding_signature, job.document_id
            )
            await self.vector.upsert(
                embedding_signature=self.ai.embedding_signature,
                ids=chunk_ids,
                embeddings=embeddings,
                documents=[item.text for item in chunks],
                metadatas=metadatas,
            )
            self._set_progress(job_id, 85)
            self._commit_index(job_id, chunks, chunk_ids)
            self._set_progress(job_id, 100, completed=True)
        except Exception as exc:
            logger.exception("Indexing job %s failed", job_id)
            try:
                await self.vector.delete_document(
                    self.ai.embedding_signature, self._job_document_id(job_id)
                )
            except Exception:
                logger.exception("Failed to clean partially indexed vectors")
            self._fail_job(job_id, str(exc))

    def _job_document_id(self, job_id: str) -> str:
        with SessionLocal() as db:
            job = db.get(IndexJob, job_id)
            return job.document_id if job else ""

    def _commit_index(
        self, job_id: str, chunks: list[ParsedChunk], chunk_ids: list[str]
    ) -> None:
        with SessionLocal() as db:
            job = db.get(IndexJob, job_id)
            if not job:
                raise RuntimeError("索引任务不存在")
            document = db.get(Document, job.document_id)
            if not document:
                raise RuntimeError("文档不存在")
            old_superseded = (
                db.get(Document, document.supersedes_id)
                if document.supersedes_id
                else None
            )
            old_chunks = list(
                db.scalars(select(Chunk).where(Chunk.document_id == document.id))
            )
            if old_chunks:
                ids = [item.id for item in old_chunks]
                db.execute(delete(Chunk).where(Chunk.id.in_(ids)))
                for chunk_id in ids:
                    db.execute(
                        text("DELETE FROM chunk_fts WHERE chunk_id = :chunk_id"),
                        {"chunk_id": chunk_id},
                    )
            for chunk, chunk_id in zip(chunks, chunk_ids, strict=True):
                db.add(
                    Chunk(
                        id=chunk_id,
                        document_id=document.id,
                        knowledge_base_id=document.knowledge_base_id,
                        text=chunk.text,
                        search_text=chunk.search_text,
                        page_number=chunk.page_number,
                        sheet_name=chunk.sheet_name,
                        row_number=chunk.row_number,
                        chunk_index=chunk.chunk_index,
                        embedding_model=self.ai.embedding_signature,
                    )
                )
                db.execute(
                    text(
                        "INSERT INTO chunk_fts(chunk_id, tokenized_text) "
                        "VALUES (:chunk_id, :tokenized_text)"
                    ),
                    {"chunk_id": chunk_id, "tokenized_text": chunk.search_text},
                )
            document.status = "active"
            document.is_active = True
            document.chunk_count = len(chunks)
            document.embedding_model = self.ai.embedding_signature
            document.error_message = ""
            if old_superseded:
                old_superseded.is_active = False
                old_superseded.status = "superseded"
                old_ids = [item.id for item in old_superseded.chunks]
                for old_chunk_id in old_ids:
                    db.execute(
                        text("DELETE FROM chunk_fts WHERE chunk_id = :chunk_id"),
                        {"chunk_id": old_chunk_id},
                    )
                db.execute(delete(Chunk).where(Chunk.document_id == old_superseded.id))
            kb = db.get(KnowledgeBase, document.knowledge_base_id)
            if kb:
                kb.revision += 1
            db.commit()
            if old_superseded:
                # Chroma cleanup happens after the SQLite transaction becomes authoritative.
                self._cleanup_superseded_vectors(old_superseded.id)

    def _cleanup_superseded_vectors(self, document_id: str) -> None:
        try:
            asyncio.create_task(
                self.vector.delete_document(self.ai.embedding_signature, document_id)
            )
        except RuntimeError:
            pass

    def _set_progress(self, job_id: str, progress: int, completed: bool = False) -> None:
        with SessionLocal() as db:
            job = db.get(IndexJob, job_id)
            if not job:
                return
            job.progress = progress
            if completed:
                job.status = "completed"
                job.finished_at = utcnow()
            db.commit()

    def _fail_job(self, job_id: str, message: str) -> None:
        with SessionLocal() as db:
            job = db.get(IndexJob, job_id)
            if not job:
                return
            job.status = "failed"
            job.error_message = message[:2000]
            job.finished_at = utcnow()
            document = db.get(Document, job.document_id)
            if document:
                if document.is_active:
                    document.status = "active"
                else:
                    document.status = "failed"
                document.error_message = message[:2000]
            db.commit()
