from __future__ import annotations

import json
import sys

import httpx


BASE_URL = "http://127.0.0.1:8000"


def main() -> None:
    with httpx.Client(base_url=BASE_URL, timeout=90) as client:
        live = client.get("/api/health/live")
        live.raise_for_status()
        login = client.post(
            "/api/auth/login", json={"username": "admin", "password": "123456"}
        )
        login.raise_for_status()
        csrf = client.cookies.get("rag_csrf")
        if not csrf:
            raise RuntimeError("登录后未收到 CSRF Cookie")
        knowledge_bases = client.get("/api/knowledge-bases")
        knowledge_bases.raise_for_status()
        items = knowledge_bases.json()
        if not items:
            raise RuntimeError("没有可用知识库")
        kb_id = items[0]["id"]
        conversation = client.post(
            "/api/conversations",
            headers={"X-CSRF-Token": csrf},
            json={"title": "自动联调", "knowledge_base_id": kb_id},
        )
        conversation.raise_for_status()
        conversation_id = conversation.json()["id"]
        output = ""
        citations: list[dict] = []
        with client.stream(
            "POST",
            "/api/chat/stream",
            headers={"X-CSRF-Token": csrf},
            json={
                "conversation_id": conversation_id,
                "question": "星环 X3 的续航时间和防水等级是多少？",
                "knowledge_base_id": kb_id,
            },
        ) as response:
            response.raise_for_status()
            event = "message"
            for line in response.iter_lines():
                if line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:"):
                    payload = json.loads(line[5:].strip())
                    if event == "token":
                        output += payload.get("content", "")
                    elif event == "citations":
                        citations = payload.get("items", [])
                    elif event == "error":
                        raise RuntimeError(payload.get("message", "问答失败"))
        history = client.get(f"/api/conversations/{conversation_id}/messages")
        history.raise_for_status()
        print(f"Health: {live.json()['status']}")
        print(f"Knowledge bases: {len(items)}")
        print(f"Citations: {len(citations)}")
        print(f"History messages: {len(history.json())}")
        print(f"Answer: {output}")

        remove = client.delete(
            f"/api/conversations/{conversation_id}",
            headers={"X-CSRF-Token": csrf},
        )
        remove.raise_for_status()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"SMOKE_TEST_FAILED: {exc}", file=sys.stderr)
        raise
