from __future__ import annotations

import json

from fastapi.testclient import TestClient

from .conftest import login


def test_default_admin_can_login(client: TestClient):
    csrf = login(client)
    response = client.get("/api/auth/me")
    assert response.status_code == 200
    assert response.json()["username"] == "admin"
    assert response.json()["role"] == "admin"
    assert response.json()["must_change_password"] is True
    assert csrf


def test_registered_user_cannot_use_admin_api(client: TestClient):
    register = client.post(
        "/api/auth/register",
        json={"username": "customer01", "password": "secure-pass-123"},
    )
    assert register.status_code == 201, register.text
    csrf = login(client, "customer01", "secure-pass-123")
    response = client.get("/api/admin/knowledge-bases")
    assert response.status_code == 403
    conversation = client.post(
        "/api/conversations",
        headers={"X-CSRF-Token": csrf},
        json={"title": "我的会话", "knowledge_base_id": None},
    )
    assert conversation.status_code == 201


def test_cross_user_conversation_is_hidden(client: TestClient):
    for username in ("alice", "bob"):
        assert (
            client.post(
                "/api/auth/register",
                json={"username": username, "password": "secure-pass-123"},
            ).status_code
            == 201
        )

    alice_csrf = login(client, "alice", "secure-pass-123")
    alice_conversation = client.post(
        "/api/conversations",
        headers={"X-CSRF-Token": alice_csrf},
        json={"title": "Alice private", "knowledge_base_id": None},
    )
    assert alice_conversation.status_code == 201
    conversation_id = alice_conversation.json()["id"]

    bob_csrf = login(client, "bob", "secure-pass-123")
    response = client.get(f"/api/conversations/{conversation_id}/messages")
    assert response.status_code == 404
    assert bob_csrf


def test_csrf_is_required_for_state_change(client: TestClient):
    login(client)
    response = client.post(
        "/api/conversations",
        json={"title": "No csrf", "knowledge_base_id": None},
    )
    assert response.status_code == 403


def test_model_identity_is_answered_from_system_metadata(client: TestClient):
    login(client)
    csrf = client.cookies.get("rag_csrf")

    response = client.post(
        "/api/chat/stream",
        headers={"X-CSRF-Token": csrf},
        json={"question": "你是什么大模型？", "knowledge_base_id": None},
    )

    assert response.status_code == 200
    streamed_answer = ""
    event_name = ""
    for line in response.text.splitlines():
        if line.startswith("event:"):
            event_name = line.removeprefix("event:").strip()
        elif line.startswith("data:") and event_name == "token":
            payload = json.loads(line.removeprefix("data:").strip())
            streamed_answer += payload["content"]
    assert "deepseek-v4.1-flash" in streamed_answer
    assert "知识库中未找到相关信息" not in streamed_answer
    conversations = client.get("/api/conversations").json()
    messages = client.get(
        f"/api/conversations/{conversations[0]['id']}/messages"
    ).json()
    assert messages[-1]["role"] == "assistant"
    assert messages[-1]["citations"] == []


def test_chat_without_evidence_refuses_and_persists_history(client: TestClient):
    login(client)
    csrf = client.cookies.get("rag_csrf")
    response = client.post(
        "/api/chat/stream",
        headers={"X-CSRF-Token": csrf},
        json={"question": "不存在的商品价格是多少？", "knowledge_base_id": None},
    )
    assert response.status_code == 200
    assert "知识库中未找到相关信息" in response.text
    conversations = client.get("/api/conversations").json()
    assert len(conversations) == 1
    messages = client.get(
        f"/api/conversations/{conversations[0]['id']}/messages"
    ).json()
    assert [item["role"] for item in messages] == ["user", "assistant"]

    feedback = client.post(
        "/api/feedback",
        headers={"X-CSRF-Token": csrf},
        json={"message_id": messages[-1]["id"], "rating": "up", "comment": "清楚"},
    )
    assert feedback.status_code == 201
    stats = client.get("/api/admin/stats")
    assert stats.status_code == 200
    assert stats.json()["positive_feedback"] == 1


def test_invalid_login_is_rejected(client: TestClient):
    response = client.post(
        "/api/auth/login", json={"username": "admin", "password": "wrong-password"}
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "用户名或密码错误"


def test_login_sets_httponly_session_cookie(client: TestClient):
    response = client.post(
        "/api/auth/login", json={"username": "admin", "password": "123456"}
    )

    cookies = " ".join(response.headers.get_list("set-cookie"))
    assert response.status_code == 200
    assert "rag_session=" in cookies
    assert "HttpOnly" in cookies
    assert "rag_csrf=" in cookies
    assert "Max-Age" not in cookies
    assert "Expires=" not in cookies


def test_session_survives_refresh_requests(client: TestClient):
    login(client)
    assert client.get("/api/auth/me").status_code == 200
    assert client.get("/api/auth/me").status_code == 200
    assert client.cookies.get("rag_session") is not None


def test_untrusted_origin_is_rejected(client: TestClient):
    response = client.post(
        "/api/auth/login",
        headers={"Origin": "https://attacker.example"},
        json={"username": "admin", "password": "123456"},
    )

    assert response.status_code == 403
    assert "来源不受信任" in response.json()["detail"]


def test_password_change_revokes_existing_login(client: TestClient):
    csrf = login(client)
    changed = client.patch(
        "/api/auth/password",
        headers={"X-CSRF-Token": csrf},
        json={
            "current_password": "123456",
            "new_password": "new-secure-password",
        },
    )

    assert changed.status_code == 204
    assert client.get("/api/auth/me").status_code == 401
    assert (
        client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "123456"},
        ).status_code
        == 401
    )
    login(client, password="new-secure-password")
