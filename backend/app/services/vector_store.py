from __future__ import annotations

import asyncio
import hashlib
from dataclasses import dataclass
from threading import Lock
from typing import Any

from ..config import get_settings


@dataclass(slots=True)
class VectorMatch:
    id: str
    document: str
    metadata: dict[str, Any]
    similarity: float


class VectorStore:
    def __init__(self) -> None:
        self.settings = get_settings()
        self._client = None
        self._collections: dict[str, Any] = {}
        self._lock = Lock()

    def _get_client(self):
        if self._client is None:
            import chromadb
            from chromadb.config import Settings as ChromaSettings

            self._client = chromadb.PersistentClient(
                path=str(self.settings.chroma_path),
                settings=ChromaSettings(anonymized_telemetry=False),
            )
        return self._client

    def _collection_name(self, embedding_signature: str) -> str:
        digest = hashlib.sha1(embedding_signature.encode("utf-8")).hexdigest()[:16]
        return f"chunks_{digest}"

    def _get_collection(self, embedding_signature: str):
        with self._lock:
            if embedding_signature not in self._collections:
                self._collections[embedding_signature] = (
                    self._get_client().get_or_create_collection(
                        name=self._collection_name(embedding_signature),
                        metadata={"hnsw:space": "cosine"},
                    )
                )
            return self._collections[embedding_signature]

    async def upsert(
        self,
        *,
        embedding_signature: str,
        ids: list[str],
        embeddings: list[list[float]],
        documents: list[str],
        metadatas: list[dict[str, Any]],
    ) -> None:
        collection = self._get_collection(embedding_signature)
        await asyncio.to_thread(
            collection.upsert,
            ids=ids,
            embeddings=embeddings,
            documents=documents,
            metadatas=metadatas,
        )

    async def query(
        self,
        *,
        embedding_signature: str,
        query_embedding: list[float],
        limit: int,
        knowledge_base_ids: list[str] | None,
    ) -> list[VectorMatch]:
        collection = self._get_collection(embedding_signature)
        kwargs: dict[str, Any] = {
            "query_embeddings": [query_embedding],
            "n_results": limit,
            "include": ["documents", "metadatas", "distances"],
        }
        if knowledge_base_ids:
            kwargs["where"] = {"knowledge_base_id": {"$in": knowledge_base_ids}}
        result = await asyncio.to_thread(collection.query, **kwargs)
        ids = (result.get("ids") or [[]])[0]
        documents = (result.get("documents") or [[]])[0]
        metadatas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]
        matches: list[VectorMatch] = []
        for index, chunk_id in enumerate(ids):
            distance = float(distances[index]) if index < len(distances) else 1.0
            matches.append(
                VectorMatch(
                    id=chunk_id,
                    document=documents[index] or "",
                    metadata=metadatas[index] or {},
                    similarity=max(0.0, min(1.0, 1.0 - distance)),
                )
            )
        return matches

    async def delete_document(
        self, embedding_signature: str, document_id: str
    ) -> None:
        collection = self._get_collection(embedding_signature)
        await asyncio.to_thread(
            collection.delete, where={"document_id": document_id}
        )


vector_store = VectorStore()
