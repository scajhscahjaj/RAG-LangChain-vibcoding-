from __future__ import annotations

import hashlib
from dataclasses import dataclass

from sqlalchemy import and_, select, text
from sqlalchemy.orm import Session

from ..models import Chunk, Document, KnowledgeBase
from .ai import AIProvider, AnswerContext, RerankCandidate
from .cache import retrieval_cache
from .documents import tokenize_for_search
from .vector_store import VectorStore


@dataclass(slots=True)
class RetrievedChunk:
    chunk_id: str
    document_id: str
    knowledge_base_id: str
    document_title: str
    text: str
    page_number: int | None
    sheet_name: str
    row_number: int | None
    score: float
    rrf_score: float


def _keyword_search(
    db: Session,
    query: str,
    knowledge_base_id: str | None,
    embedding_signature: str,
    limit: int,
) -> list[tuple[str, float]]:
    tokens = [item for item in tokenize_for_search(query).split() if len(item) >= 1]
    if not tokens:
        return []
    # Quote each generated token so FTS syntax characters cannot alter the query.
    match_query = " OR ".join(f'"{item.replace(chr(34), "")}"' for item in set(tokens[:20]))
    kb_filter = " AND c.knowledge_base_id = :knowledge_base_id" if knowledge_base_id else ""
    statement = text(
        f"""
        SELECT c.id AS chunk_id, bm25(chunk_fts) AS lexical_rank
        FROM chunk_fts
        JOIN chunks c ON c.id = chunk_fts.chunk_id
        JOIN documents d ON d.id = c.document_id
        WHERE chunk_fts MATCH :match_query
          AND d.is_active = 1
          AND d.embedding_model = :embedding_signature
          {kb_filter}
        ORDER BY lexical_rank ASC
        LIMIT :limit
        """
    )
    params = {
        "match_query": match_query,
        "embedding_signature": embedding_signature,
        "limit": limit,
    }
    if knowledge_base_id:
        params["knowledge_base_id"] = knowledge_base_id
    try:
        rows = db.execute(statement, params).mappings().all()
    except Exception:
        return []
    return [(str(row["chunk_id"]), float(row["lexical_rank"])) for row in rows]


async def retrieve_chunks(
    db: Session,
    *,
    query: str,
    knowledge_base_id: str | None,
    ai: AIProvider,
    vector: VectorStore,
    top_k: int,
    rerank_top_n: int,
    score_threshold: float,
) -> list[RetrievedChunk]:
    if knowledge_base_id:
        kb = db.get(KnowledgeBase, knowledge_base_id)
        if not kb:
            return []
        revision_rows = [(kb.id, kb.revision)]
    else:
        revision_rows = list(
            db.execute(
                select(KnowledgeBase.id, KnowledgeBase.revision).order_by(
                    KnowledgeBase.id
                )
            ).all()
        )
    cache_source = "|".join(
        f"{item[0]}:{item[1]}" for item in revision_rows
    )
    cache_key = hashlib.sha256(
        f"{query}|{cache_source}|{ai.embedding_signature}|{top_k}|{rerank_top_n}".encode(
            "utf-8"
        )
    ).hexdigest()
    cached = retrieval_cache.get(cache_key)
    if cached is not None:
        return list(cached)
    query_embedding = (await ai.embed_texts([query]))[0]
    vector_matches = await vector.query(
        embedding_signature=ai.embedding_signature,
        query_embedding=query_embedding,
        limit=top_k,
        knowledge_base_ids=[knowledge_base_id] if knowledge_base_id else None,
    )

    scores: dict[str, float] = {}
    for rank, item in enumerate(vector_matches, start=1):
        scores[item.id] = scores.get(item.id, 0.0) + 1.0 / (60 + rank)
    keyword_matches = _keyword_search(
        db, query, knowledge_base_id, ai.embedding_signature, top_k
    )
    for rank, (chunk_id, _rank_value) in enumerate(keyword_matches, start=1):
        scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (60 + rank)

    if not scores:
        return []
    ranked_ids = sorted(scores, key=lambda item: scores[item], reverse=True)[: top_k * 2]
    chunks = list(
        db.scalars(
            select(Chunk)
            .join(Document, Document.id == Chunk.document_id)
            .where(
                Chunk.id.in_(ranked_ids),
                Document.is_active.is_(True),
                Document.embedding_model == ai.embedding_signature,
            )
        )
    )
    if not chunks:
        return []
    by_id = {chunk.id: chunk for chunk in chunks}
    candidates = [
        RerankCandidate(id=chunk_id, text=by_id[chunk_id].text)
        for chunk_id in ranked_ids
        if chunk_id in by_id
    ]
    reranked: list[RerankCandidate]
    try:
        reranked = await ai.rerank(query, candidates)
    except Exception:
        reranked = sorted(
            candidates, key=lambda item: scores.get(item.id, 0.0), reverse=True
        )
        for item in reranked:
            item.score = min(1.0, scores.get(item.id, 0.0) * 10)

    title_map = {
        document_id: title
        for document_id, title in db.execute(
            select(Document.id, Document.title).where(
                Document.id.in_({by_id[item.id].document_id for item in reranked})
            )
        ).all()
    }
    output: list[RetrievedChunk] = []
    for item in reranked:
        if item.score < score_threshold:
            continue
        chunk = by_id[item.id]
        output.append(
            RetrievedChunk(
                chunk_id=chunk.id,
                document_id=chunk.document_id,
                knowledge_base_id=chunk.knowledge_base_id,
                document_title=title_map.get(chunk.document_id, "知识库文档"),
                text=chunk.text,
                page_number=chunk.page_number,
                sheet_name=chunk.sheet_name,
                row_number=chunk.row_number,
                score=round(float(item.score), 4),
                rrf_score=scores.get(item.id, 0.0),
            )
        )
        if len(output) >= rerank_top_n:
            break
    retrieval_cache.set(cache_key, output)
    return output


def to_answer_contexts(chunks: list[RetrievedChunk]) -> list[AnswerContext]:
    return [
        AnswerContext(index=index, text=chunk.text, title=chunk.document_title)
        for index, chunk in enumerate(chunks, start=1)
    ]
