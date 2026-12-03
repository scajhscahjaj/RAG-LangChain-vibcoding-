from __future__ import annotations

import pytest

from app.config import Settings
from app.services.ai import BailianAIProvider
from app.services.system_info import (
    build_system_info_reply,
    detect_system_info_request,
    split_system_reply,
)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("你是什么大模型？", "identity"),
        ("系统当前使用哪个模型", "identity"),
        ("你能做什么？", "capabilities"),
        ("这里一共有多少个知识库？", "knowledge_base_stats"),
        ("星环 X3 支持什么模型？", None),
        ("星环 X3 的续航是多少？", None),
    ],
)
def test_system_question_intent_detection(question, expected):
    assert detect_system_info_request(question) == expected


def test_identity_reply_reports_configured_model_without_guessing():
    settings = Settings(
        _env_file=None,
        ai_mode="bailian",
        bailian_api_key="test-key",
        bailian_chat_model="deepseek-v4.1-flash",
    )
    ai = BailianAIProvider(settings)

    reply = build_system_info_reply("identity", ai=ai, settings=settings)

    assert "deepseek-v4.1-flash" in reply
    assert "阿里云百炼" in reply
    assert "知识库" in reply


def test_system_reply_stream_chunks_reassemble_without_data_loss():
    original = "当前系统共有 3 个知识库，商品问题需要依据知识库资料回答。"

    assert "".join(split_system_reply(original, size=7)) == original
