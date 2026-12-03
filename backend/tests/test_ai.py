from __future__ import annotations

import math

import pytest

from app.config import Settings
from app.services.ai import (
    AnswerContext,
    MockAIProvider,
    RerankCandidate,
    build_ai_provider,
)


@pytest.mark.asyncio
async def test_mock_embedding_is_deterministic_and_normalized():
    provider = MockAIProvider()

    first, second = await provider.embed_texts(["星环 X3 续航 10 天"] * 2)

    assert first == second
    assert len(first) == 384
    assert math.isclose(sum(value * value for value in first), 1.0, rel_tol=1e-6)


@pytest.mark.asyncio
async def test_mock_reranker_puts_relevant_product_text_first():
    provider = MockAIProvider()
    candidates = [
        RerankCandidate("warranty", "商品保修期为 12 个月。"),
        RerankCandidate("battery", "星环 X3 的典型续航为 10 天。"),
    ]

    ranked = await provider.rerank("星环 X3 续航多久", candidates)

    assert ranked[0].id == "battery"
    assert ranked[0].score >= ranked[1].score


@pytest.mark.asyncio
async def test_mock_answer_refuses_when_no_context_exists():
    provider = MockAIProvider()

    answer = "".join(
        [
            token
            async for token in provider.stream_answer(
                "不存在的商品价格是多少？", [], [], ""
            )
        ]
    )

    assert answer == "知识库中未找到相关信息。"


@pytest.mark.asyncio
async def test_mock_answer_contains_source_number_when_context_exists():
    provider = MockAIProvider()

    answer = "".join(
        [
            token
            async for token in provider.stream_answer(
                "星环 X3 续航多久？",
                [AnswerContext(1, "星环 X3 的典型续航为 10 天。", "商品资料")],
                [],
                "",
            )
        ]
    )

    assert "10 天" in answer
    assert "[1]" in answer


@pytest.mark.asyncio
async def test_mock_query_rewrite_uses_recent_conversation():
    provider = MockAIProvider()

    rewritten = await provider.rewrite_query(
        "它的续航多久？", [("assistant", "你在咨询星环 X3。")]
    )

    assert "星环 X3" in rewritten
    assert "续航" in rewritten


def test_missing_bailian_key_falls_back_to_mock_provider():
    settings = Settings(
        _env_file=None,
        ai_mode="bailian",
        bailian_api_key="",
    )

    provider = build_ai_provider(settings)

    assert provider.mode == "mock"
