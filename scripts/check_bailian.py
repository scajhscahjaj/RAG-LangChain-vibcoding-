from __future__ import annotations

import asyncio
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.config import get_settings  # noqa: E402
from app.services.ai import BailianAIProvider, RerankCandidate  # noqa: E402


async def main() -> None:
    settings = get_settings()
    if not settings.bailian_api_key:
        raise SystemExit("BAILIAN_API_KEY 未配置")
    provider = BailianAIProvider(settings)
    print(f"Chat model: {provider.chat_model}")
    embeddings = await provider.embed_texts(["星环 X3 续航 10 天", "售后保修 12 个月"])
    print(f"Embedding OK: count={len(embeddings)}, dimensions={len(embeddings[0])}")
    reranked = await provider.rerank(
        "星环 X3 续航多久",
        [
            RerankCandidate("a", "星环 X3 典型续航为 10 天。"),
            RerankCandidate("b", "售后保修期限为 12 个月。"),
        ],
    )
    print(f"Rerank OK: {[(item.id, round(item.score, 4)) for item in reranked]}")
    from app.services.ai import AnswerContext

    answer = ""
    try:
        async for token in provider.stream_answer(
            "星环 X3 的续航多久？",
            [AnswerContext(1, "星环 X3 典型续航为 10 天。", "演示资料")],
            [],
            "",
        ):
            answer += token
        print(f"Chat OK: {answer}")
    except Exception as exc:
        print(f"Chat failed: {exc}")
        raise


if __name__ == "__main__":
    asyncio.run(main())
