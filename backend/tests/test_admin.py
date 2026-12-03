from __future__ import annotations

from .conftest import login


def test_admin_can_create_and_update_knowledge_base(admin_client):
    client, csrf = admin_client
    created = client.post(
        "/api/admin/knowledge-bases",
        headers={"X-CSRF-Token": csrf},
        json={
            "name": "测试商品库",
            "description": "自动化测试",
            "category": "测试分类",
        },
    )
    assert created.status_code == 201, created.text
    kb_id = created.json()["id"]
    updated = client.patch(
        f"/api/admin/knowledge-bases/{kb_id}",
        headers={"X-CSRF-Token": csrf},
        json={"description": "更新后的描述"},
    )
    assert updated.status_code == 200
    assert updated.json()["description"] == "更新后的描述"
    available = client.get("/api/knowledge-bases")
    assert available.status_code == 200
    assert any(item["id"] == kb_id for item in available.json())


def test_invalid_upload_extension_is_rejected(admin_client):
    client, csrf = admin_client
    kb = client.post(
        "/api/admin/knowledge-bases",
        headers={"X-CSRF-Token": csrf},
        json={"name": "文件校验库", "description": "", "category": "测试"},
    ).json()
    response = client.post(
        f"/api/admin/knowledge-bases/{kb['id']}/documents",
        headers={"X-CSRF-Token": csrf},
        files={"file": ("malware.exe", b"not executable", "application/octet-stream")},
    )
    assert response.status_code == 400


def test_valid_text_upload_creates_document_and_index_job(admin_client):
    client, csrf = admin_client
    kb = client.post(
        "/api/admin/knowledge-bases",
        headers={"X-CSRF-Token": csrf},
        json={"name": "上传测试库", "description": "", "category": "测试"},
    ).json()

    uploaded = client.post(
        f"/api/admin/knowledge-bases/{kb['id']}/documents",
        headers={"X-CSRF-Token": csrf},
        files={
            "file": (
                "商品说明.txt",
                "星环 X3 的典型续航为 10 天。".encode("utf-8"),
                "text/plain",
            )
        },
    )

    assert uploaded.status_code == 202, uploaded.text
    assert uploaded.json()["status"] == "queued"
    assert uploaded.json()["is_active"] is False
    jobs = client.get("/api/admin/index-jobs")
    assert jobs.status_code == 200
    assert any(
        item["document_id"] == uploaded.json()["id"] and item["status"] == "queued"
        for item in jobs.json()
    )


def test_admin_cannot_disable_the_admin_account(admin_client):
    client, csrf = admin_client
    users = client.get("/api/admin/users").json()
    admin = next(item for item in users if item["username"] == "admin")

    response = client.patch(
        f"/api/admin/users/{admin['id']}/status",
        headers={"X-CSRF-Token": csrf},
        json={"is_active": False},
    )

    assert response.status_code == 400
    assert "不能停用管理员账号" in response.json()["detail"]


def test_disabling_user_revokes_existing_session(client):
    registered = client.post(
        "/api/auth/register",
        json={"username": "disabled_user", "password": "secure-pass-123"},
    )
    assert registered.status_code == 201, registered.text
    user_csrf = login(client, "disabled_user", "secure-pass-123")
    user_cookies = dict(client.cookies)
    assert client.get("/api/auth/me").status_code == 200
    assert user_csrf

    admin_csrf = login(client)
    users = client.get("/api/admin/users").json()
    user = next(item for item in users if item["username"] == "disabled_user")
    disabled = client.patch(
        f"/api/admin/users/{user['id']}/status",
        headers={"X-CSRF-Token": admin_csrf},
        json={"is_active": False},
    )
    assert disabled.status_code == 200

    client.cookies.clear()
    client.cookies.update(user_cookies)
    assert client.get("/api/auth/me").status_code == 401
