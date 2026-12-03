from __future__ import annotations

import pytest
from sqlalchemy import select, text

from app.database import SessionLocal
from app.models import Chunk, Document, KnowledgeBase, User
from app.services.ai import MockAIProvider
from app.services.cache import retrieval_cache
from app.services.rag import retrieve_chunks
from app.services.vector_store import VectorStore


class CountingMockAI(MockAIProvider):
    def __init__(self) -> None:
        super().__init__()
        self.embedding_calls = 0

    async def embed_texts(self, texts):
        self.embedding_calls += 1
        return await super().embed_texts(texts)


def _create_kb_chunk(
    *,
    kb_name: str,
    text_value: str,
    chunk_id: str,
    ai: MockAIProvider,
) -> tuple[str, str]:
    with SessionLocal() as db:
        admin = db.scalar(select(User).where(User.username == "admin"))
        assert admin
        kb = KnowledgeBase(
            name=kb_name,
            category="测试",
            description="",
            created_by=admin.id,
        )
        db.add(kb)
        db.flush()
        document = Document(
            knowledge_base_id=kb.id,
            title=f"{kb_name}文档",
            original_filename=f"{kb_name}.md",
            stored_path="unused",
            status="active",
            is_active=True,
            chunk_count=1,
            embedding_model=ai.embedding_signature,
        )
        db.add(document)
        db.flush()
        db.add(
            Chunk(
                id=chunk_id,
                document_id=document.id,
                knowledge_base_id=kb.id,
                text=text_value,
                search_text=text_value,
                chunk_index=0,
                embedding_model=ai.embedding_signature,
            )
        )
        db.execute(
            text(
                "INSERT INTO chunk_fts(chunk_id, tokenized_text) "
                "VALUES (:chunk_id, :tokenized_text)"
            ),
            {"chunk_id": chunk_id, "tokenized_text": text_value},
        )
        db.commit()
        return kb.id, document.id


@pytest.mark.asyncio
async def test_all_knowledge_base_scope_uses_keyword_fallback():
    ai = MockAIProvider()
    _create_kb_chunk(
        kb_name="全部范围回归测试",
        text_value="回归 测试 商品 有效 续航 12 小时",
        chunk_id="regression-chunk-1",
        ai=ai,
    )
    with SessionLocal() as db:
        results = await retrieve_chunks(
            db,
            query="这款商品有效续航是多少？",
            knowledge_base_id=None,
            ai=ai,
            vector=VectorStore(),
            top_k=10,
            rerank_top_n=5,
            score_threshold=0.01,
        )
        assert results
        assert results[0].chunk_id == "regression-chunk-1"


@pytest.mark.asyncio
async def test_selected_knowledge_base_excludes_other_libraries():
    ai = MockAIProvider()
    selected_kb_id, _ = _create_kb_chunk(
        kb_name="选中商品库",
        text_value="商品 续航 10 小时",
        chunk_id="selected-chunk",
        ai=ai,
    )
    _create_kb_chunk(
        kb_name="其他商品库",
        text_value="商品 续航 20 小时",
        chunk_id="other-chunk",
        ai=ai,
    )

    with SessionLocal() as db:
        results = await retrieve_chunks(
            db,
            query="商品续航多少小时",
            knowledge_base_id=selected_kb_id,
            ai=ai,
            vector=VectorStore(),
            top_k=10,
            rerank_top_n=5,
            score_threshold=0.01,
        )

    assert [item.chunk_id for item in results] == ["selected-chunk"]


@pytest.mark.asyncio
async def test_retrieval_cache_reuses_result_until_kb_revision_changes():
    ai = CountingMockAI()
    kb_id, _ = _create_kb_chunk(
        kb_name="缓存测试库",
        text_value="缓存 商品 续航 10 天",
        chunk_id="cache-chunk",
        ai=ai,
    )

    with SessionLocal() as db:
        first = await retrieve_chunks(
            db,
            query="缓存商品续航",
            knowledge_base_id=kb_id,
            ai=ai,
            vector=VectorStore(),
            top_k=10,
            rerank_top_n=5,
            score_threshold=0.01,
        )
        second = await retrieve_chunks(
            db,
            query="缓存商品续航",
            knowledge_base_id=kb_id,
            ai=ai,
            vector=VectorStore(),
            top_k=10,
            rerank_top_n=5,
            score_threshold=0.01,
        )
        assert [item.chunk_id for item in first] == ["cache-chunk"]
        assert [item.chunk_id for item in second] == ["cache-chunk"]
        assert ai.embedding_calls == 1

        kb = db.get(KnowledgeBase, kb_id)
        assert kb
        kb.revision += 1
        db.commit()
        await retrieve_chunks(
            db,
            query="缓存商品续航",
            knowledge_base_id=kb_id,
            ai=ai,
            vector=VectorStore(),
            top_k=10,
            rerank_top_n=5,
            score_threshold=0.01,
        )
        assert ai.embedding_calls == 2
