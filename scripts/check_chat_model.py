from __future__ import annotations

import asyncio
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.config import get_settings  # noqa: E402
from app.services.ai import AnswerContext, BailianAIProvider  # noqa: E402


async def main() -> None:
    settings = get_settings()
    provider = BailianAIProvider(settings)
    answer = ""
    async for token in provider.stream_answer(
        "星环 X3 的典型续航是多少天？",
        [AnswerContext(1, "星环 X3 的典型续航为 10 天。", "连接测试资料")],
        [],
        "",
    ):
        answer += token
    print(f"Model: {provider.chat_model}")
    print(f"Response: {answer}")


if __name__ == "__main__":
    asyncio.run(main())
