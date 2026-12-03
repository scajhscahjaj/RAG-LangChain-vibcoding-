from __future__ import annotations

import re
from typing import Literal

from ..config import Settings
from .ai import AIProvider


SystemInfoKind = Literal["identity", "capabilities", "knowledge_base_stats"]


def detect_system_info_request(question: str) -> SystemInfoKind | None:
    normalized = re.sub(r"\s+", "", question).lower()

    if "知识库" in normalized and re.search(
        r"(多少|几个|数量|总数|包含|共有)", normalized
    ):
        return "knowledge_base_stats"

    asks_about_self = any(
        marker in normalized for marker in ("你", "系统", "平台", "当前")
    )
    asks_about_model = any(
        marker in normalized
        for marker in ("大模型", "模型", "deepseek", "qwen")
    )
    asks_identity = any(
        marker in normalized
        for marker in ("你是谁", "什么ai", "什么ai助手", "介绍一下你")
    )
    if asks_about_self and (asks_about_model or asks_identity):
        return "identity"

    if any(
        marker in normalized
        for marker in ("你能做什么", "你可以做什么", "有什么功能", "有哪些能力")
    ):
        return "capabilities"
    return None


def build_system_info_reply(
    kind: SystemInfoKind,
    *,
    ai: AIProvider,
    settings: Settings,
    knowledge_base_count: int = 0,
    active_document_count: int = 0,
    chunk_count: int = 0,
) -> str:
    if ai.mode == "mock":
        provider_label = "演示模式"
    else:
        provider_label = "阿里云百炼"

    if kind == "identity":
        if ai.mode == "mock":
            return (
                f"当前系统处于演示模式；正式配置的回答模型是 "
                f"{settings.bailian_chat_model}，正式环境通过阿里云百炼兼容接口调用。"
                f"知识检索使用 {settings.bailian_embedding_model}。"
                "商品问题仍然严格按照知识库资料回答，并在答案中显示引用。"
            )
        return (
            f"当前系统使用的回答模型是 {ai.chat_model}，通过{provider_label}调用。"
            f"知识检索使用 {ai.embedding_model}，候选结果由云端语义重排序处理。"
            "商品问题仍然严格按照知识库资料回答，并在答案中显示引用。"
        )
    if kind == "capabilities":
        return (
            "我可以管理并检索企业商品知识库，回答商品参数、型号差异、售后退换和"
            "使用说明等问题。商品回答只使用知识库证据，并提供可展开的引用片段。"
        )
    return (
        f"当前系统共有 {knowledge_base_count} 个知识库、"
        f"{active_document_count} 份可用文档和 {chunk_count} 个可检索片段。"
        "你可以选择单个知识库或全部知识库进行提问。"
    )


def split_system_reply(text: str, size: int = 24) -> list[str]:
    return [text[index : index + size] for index in range(0, len(text), size)]
