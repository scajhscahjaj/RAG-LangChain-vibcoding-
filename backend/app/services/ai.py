from __future__ import annotations

import asyncio
import hashlib
import math
import re
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Any

import httpx
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate

from ..config import Settings, get_settings


class AIProviderError(RuntimeError):
    pass


class AIQuotaError(AIProviderError):
    pass


class AIAuthenticationError(AIProviderError):
    pass


@dataclass(slots=True)
class RerankCandidate:
    id: str
    text: str
    score: float = 0.0


@dataclass(slots=True)
class AnswerContext:
    index: int
    text: str
    title: str


class AIProvider:
    mode = "base"

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._chat_semaphore = asyncio.Semaphore(self.settings.max_concurrent_chat)
        self._llm = None

    @property
    def configured(self) -> bool:
        return True

    @property
    def chat_model(self) -> str:
        return "mock-qwen"

    @property
    def embedding_model(self) -> str:
        return "mock-embedding"

    @property
    def rerank_model(self) -> str:
        return "mock-rerank"

    @property
    def embedding_signature(self) -> str:
        raw = f"{self.mode}:{self.embedding_model}".encode("utf-8")
        return hashlib.sha256(raw).hexdigest()[:16]

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        raise NotImplementedError

    async def rerank(
        self, query: str, candidates: Sequence[RerankCandidate]
    ) -> list[RerankCandidate]:
        raise NotImplementedError

    async def rewrite_query(
        self, question: str, recent_messages: Sequence[tuple[str, str]]
    ) -> str:
        return question

    async def stream_answer(
        self,
        question: str,
        contexts: Sequence[AnswerContext],
        recent_messages: Sequence[tuple[str, str]],
        summary: str,
    ) -> AsyncIterator[str]:
        raise NotImplementedError

    async def summarize(
        self, previous_summary: str, messages: Sequence[tuple[str, str]]
    ) -> str:
        text = "\n".join(f"{role}: {content}" for role, content in messages)
        return (previous_summary + "\n" + text).strip()[-2500:]

    async def health(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "configured": self.configured,
            "chat_model": self.chat_model,
            "embedding_model": self.embedding_model,
            "rerank_model": self.rerank_model,
            "message": "演示模式使用确定性本地算法，不会调用外部服务。",
        }


def _char_features(text: str) -> list[str]:
    compact = re.sub(r"\s+", "", text.lower())
    if not compact:
        return []
    features = list(compact)
    features.extend(compact[index : index + 2] for index in range(len(compact) - 1))
    return features


def _mock_embedding(text: str, dimensions: int = 384) -> list[float]:
    vector = [0.0] * dimensions
    for feature in _char_features(text):
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        value = int.from_bytes(digest, "big")
        index = value % dimensions
        sign = -1.0 if value & 1 else 1.0
        vector[index] += sign
    norm = math.sqrt(sum(item * item for item in vector))
    if norm:
        vector = [item / norm for item in vector]
    return vector


def _lexical_score(query: str, text: str) -> float:
    query_features = set(_char_features(query))
    if not query_features:
        return 0.0
    text_features = set(_char_features(text))
    overlap = len(query_features & text_features)
    coverage = overlap / len(query_features)
    density = overlap / max(1, len(text_features))
    return min(1.0, coverage * 0.85 + density * 0.15)


class MockAIProvider(AIProvider):
    mode = "mock"

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        await asyncio.sleep(0)
        return [_mock_embedding(text) for text in texts]

    async def rerank(
        self, query: str, candidates: Sequence[RerankCandidate]
    ) -> list[RerankCandidate]:
        scored = [
            RerankCandidate(item.id, item.text, _lexical_score(query, item.text))
            for item in candidates
        ]
        return sorted(scored, key=lambda item: item.score, reverse=True)

    async def rewrite_query(
        self, question: str, recent_messages: Sequence[tuple[str, str]]
    ) -> str:
        if not recent_messages:
            return question
        return f"{recent_messages[-1][1]} {question}".strip()

    async def stream_answer(
        self,
        question: str,
        contexts: Sequence[AnswerContext],
        recent_messages: Sequence[tuple[str, str]],
        summary: str,
    ) -> AsyncIterator[str]:
        if not contexts:
            answer = "知识库中未找到相关信息。"
        else:
            ranked = sorted(
                contexts, key=lambda item: _lexical_score(question, item.text), reverse=True
            )
            useful = [item for item in ranked if _lexical_score(question, item.text) > 0.04]
            if not useful:
                useful = list(contexts[:1])
            sentences: list[str] = []
            for item in useful[:2]:
                clean = re.sub(r"\s+", " ", item.text).strip()
                sentences.append(f"{clean[:260]} [{item.index}]")
            answer = "根据知识库资料，" + "；".join(sentences) + "。"
        for index in range(0, len(answer), 12):
            await asyncio.sleep(0.008)
            yield answer[index : index + 12]

    async def summarize(
        self, previous_summary: str, messages: Sequence[tuple[str, str]]
    ) -> str:
        compact = "；".join(content[:100] for _, content in messages[-8:])
        return f"{previous_summary}\n{compact}".strip()[-1800:]


class BailianAIProvider(AIProvider):
    mode = "bailian"

    def __init__(self, settings: Settings | None = None) -> None:
        super().__init__(settings)
        if not self.settings.bailian_api_key:
            raise AIAuthenticationError("BAILIAN_API_KEY 尚未配置")

    @property
    def configured(self) -> bool:
        return bool(self.settings.bailian_api_key)

    @property
    def chat_model(self) -> str:
        return self.settings.bailian_chat_model

    @property
    def embedding_model(self) -> str:
        return self.settings.bailian_embedding_model

    @property
    def rerank_model(self) -> str:
        return self.settings.bailian_rerank_model

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.settings.bailian_api_key}",
            "Content-Type": "application/json",
            "User-Agent": "langchain-rag-demo/1.0",
        }

    async def _request(
        self,
        method: str,
        url: str,
        *,
        retries: int = 2,
        **kwargs: Any,
    ) -> httpx.Response:
        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(self.settings.ai_timeout_seconds, connect=15.0)
                ) as client:
                    response = await client.request(
                        method, url, headers=self._headers(), **kwargs
                    )
                if response.status_code in {401, 403}:
                    raise AIAuthenticationError(
                        "百炼鉴权失败，请检查北京区域 API Key 和模型权限"
                    )
                if response.status_code == 429:
                    raise AIQuotaError("百炼调用频率或配额已达到上限")
                if response.status_code >= 500 and attempt < retries:
                    await asyncio.sleep(0.7 * (2**attempt))
                    continue
                response.raise_for_status()
                return response
            except AIProviderError:
                raise
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_error = exc
                if attempt < retries:
                    await asyncio.sleep(0.7 * (2**attempt))
                    continue
            except httpx.HTTPStatusError as exc:
                detail = ""
                try:
                    payload = exc.response.json()
                    detail = str(payload.get("message") or payload.get("code") or "")
                except Exception:
                    detail = exc.response.text[:300]
                raise AIProviderError(
                    f"百炼请求失败（HTTP {exc.response.status_code}）{': ' + detail if detail else ''}"
                ) from exc
        raise AIProviderError(f"无法连接百炼服务：{last_error or '未知网络错误'}")

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        results: list[list[float]] = []
        batch_size = 10
        for start in range(0, len(texts), batch_size):
            batch = list(texts[start : start + batch_size])
            response = await self._request(
                "POST",
                f"{self.settings.bailian_base_url.rstrip('/')}/embeddings",
                json={"model": self.embedding_model, "input": batch, "encoding_format": "float"},
            )
            payload = response.json()
            ordered = sorted(payload.get("data", []), key=lambda item: item.get("index", 0))
            if len(ordered) != len(batch):
                raise AIProviderError("百炼向量返回数量与请求数量不一致")
            results.extend([list(item["embedding"]) for item in ordered])
        return results

    async def rerank(
        self, query: str, candidates: Sequence[RerankCandidate]
    ) -> list[RerankCandidate]:
        if not candidates:
            return []
        body = {
            "model": self.rerank_model,
            "input": {
                "query": query,
                "documents": [item.text for item in candidates],
            },
            "parameters": {
                "return_documents": False,
                "top_n": min(len(candidates), self.settings.rerank_top_n * 2),
            },
        }
        try:
            response = await self._request(
                "POST",
                f"{self.settings.bailian_native_base_url.rstrip('/')}/services/rerank/text-rerank/text-rerank",
                json=body,
                retries=0,
            )
            payload = response.json()
            rows = payload.get("output", {}).get("results", [])
            output: list[RerankCandidate] = []
            for row in rows:
                index = int(row.get("index", -1))
                if 0 <= index < len(candidates):
                    item = candidates[index]
                    output.append(
                        RerankCandidate(
                            id=item.id,
                            text=item.text,
                            score=float(row.get("relevance_score", 0.0)),
                        )
                    )
            if not output:
                raise AIProviderError("百炼重排序返回格式异常")
            return sorted(output, key=lambda item: item.score, reverse=True)
        except (AIAuthenticationError, AIProviderError):
            # Some workspace keys support chat/embedding but not the native
            # text-rerank endpoint. Cloud embedding cosine remains a useful
            # semantic second-stage ranker and keeps data on the same provider.
            vectors = await self.embed_texts([query, *[item.text for item in candidates]])
            query_vector = vectors[0]
            query_norm = math.sqrt(sum(value * value for value in query_vector)) or 1.0
            output = []
            for item, vector in zip(candidates, vectors[1:], strict=True):
                norm = math.sqrt(sum(value * value for value in vector)) or 1.0
                similarity = sum(
                    left * right for left, right in zip(query_vector, vector, strict=True)
                ) / (query_norm * norm)
                output.append(
                    RerankCandidate(
                        id=item.id,
                        text=item.text,
                        score=max(0.0, min(1.0, (similarity + 1.0) / 2.0)),
                    )
                )
            return sorted(output, key=lambda item: item.score, reverse=True)

    def _get_llm(self):
        if self._llm is None:
            from langchain_openai import ChatOpenAI

            self._llm = ChatOpenAI(
                model=self.chat_model,
                api_key=self.settings.bailian_api_key,
                base_url=self.settings.bailian_base_url,
                temperature=0.1,
                timeout=self.settings.ai_timeout_seconds,
                max_retries=2,
            )
        return self._llm

    async def rewrite_query(
        self, question: str, recent_messages: Sequence[tuple[str, str]]
    ) -> str:
        if not recent_messages:
            return question
        history = "\n".join(f"{role}: {content}" for role, content in recent_messages[-6:])
        prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "将用户追问改写成可独立检索的问题。只输出改写后的问题，不回答问题。"
                    "不要改变型号、数字、价格等事实。",
                ),
                ("human", "最近对话：\n{history}\n\n当前追问：{question}"),
            ]
        )
        chain = prompt | self._get_llm() | StrOutputParser()
        try:
            rewritten = await chain.ainvoke({"history": history, "question": question})
            return rewritten.strip()[:1000] or question
        except Exception:
            return question

    async def stream_answer(
        self,
        question: str,
        contexts: Sequence[AnswerContext],
        recent_messages: Sequence[tuple[str, str]],
        summary: str,
    ) -> AsyncIterator[str]:
        if not contexts:
            yield "知识库中未找到相关信息。"
            return
        context_text = "\n\n".join(
            f"[{item.index}] 文档：{item.title}\n{item.text}" for item in contexts
        )
        history = "\n".join(f"{role}: {content}" for role, content in recent_messages[-6:])
        prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "你是电商知识库客服。只能依据提供的知识库资料回答。"
                    "每个事实结论后必须使用 [1] 这样的编号引用资料。"
                    "资料不足时只回答“知识库中未找到相关信息。”，禁止猜测。"
                    "不要输出知识库外的商品参数、价格或承诺。",
                ),
                (
                    "human",
                    "历史摘要：{summary}\n最近对话：{history}\n\n"
                    "知识库资料：\n{context}\n\n用户问题：{question}",
                ),
            ]
        )
        chain = prompt | self._get_llm() | StrOutputParser()
        async with self._chat_semaphore:
            try:
                async for token in chain.astream(
                    {
                        "summary": summary,
                        "history": history,
                        "context": context_text,
                        "question": question,
                    }
                ):
                    yield token
            except Exception as exc:
                detail = str(exc)
                if "Free quota exhausted" in detail or "free tier only" in detail:
                    raise AIQuotaError(
                        "百炼免费额度已用尽。请登录百炼控制台充值，或关闭“仅使用免费额度”模式后重试。"
                    ) from exc
                if "429" in detail or "rate limit" in detail.lower():
                    raise AIQuotaError(
                        "百炼调用频率过高，请稍后重试或检查账号配额。"
                    ) from exc
                if "401" in detail or "403" in detail:
                    raise AIAuthenticationError(
                        "百炼拒绝访问当前模型，请检查模型权限、账户余额和仅免费额度设置。"
                    ) from exc
                raise AIProviderError("百炼生成回答失败，请稍后重试") from exc

    async def summarize(
        self, previous_summary: str, messages: Sequence[tuple[str, str]]
    ) -> str:
        history = "\n".join(f"{role}: {content}" for role, content in messages[-10:])
        prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "压缩会话摘要，保留商品型号、用户偏好、已确认事实和未解决问题。"
                    "不得添加新事实，控制在 500 字以内。",
                ),
                ("human", "已有摘要：{summary}\n新增对话：{history}"),
            ]
        )
        chain = prompt | self._get_llm() | StrOutputParser()
        try:
            return (
                await chain.ainvoke({"summary": previous_summary, "history": history})
            ).strip()
        except Exception:
            return super().summarize(previous_summary, messages)

    async def health(self) -> dict[str, Any]:
        configured = self.configured
        return {
            "mode": self.mode,
            "configured": configured,
            "chat_model": self.chat_model,
            "embedding_model": self.embedding_model,
            "rerank_model": self.rerank_model,
            "message": (
                "百炼配置已加载；若账号未开通原生重排序，将自动使用云端向量语义重排序。"
                if configured
                else "百炼 API Key 尚未配置。"
            ),
        }


def build_ai_provider(settings: Settings | None = None) -> AIProvider:
    resolved = settings or get_settings()
    if resolved.ai_mode == "mock":
        return MockAIProvider(resolved)
    try:
        return BailianAIProvider(resolved)
    except AIAuthenticationError:
        return MockAIProvider(resolved)
