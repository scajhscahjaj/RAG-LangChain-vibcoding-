from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


TEST_ROOT = Path(tempfile.mkdtemp(prefix="rag-test-"))
os.environ.update(
    {
        "APP_ENV": "test",
        "AI_MODE": "mock",
        "DATABASE_PATH": str(TEST_ROOT / "db" / "test.db"),
        "CHROMA_PATH": str(TEST_ROOT / "chroma"),
        "UPLOADS_PATH": str(TEST_ROOT / "uploads"),
        "TEMP_PATH": str(TEST_ROOT / "tmp"),
        "DATA_DIR": str(TEST_ROOT),
    }
)

from app.main import app  # noqa: E402
from app.database import Base, engine, init_db  # noqa: E402
from app.security import rate_limiter  # noqa: E402
from app.services.cache import retrieval_cache  # noqa: E402


def _reset_test_database() -> None:
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP TABLE IF EXISTS chunk_fts")
    Base.metadata.drop_all(bind=engine)
    init_db()
    retrieval_cache.clear()
    rate_limiter.clear()


@pytest.fixture()
def client():
    _reset_test_database()
    with TestClient(app) as test_client:
        yield test_client


def login(client: TestClient, username: str = "admin", password: str = "123456") -> str:
    response = client.post(
        "/api/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text
    csrf = client.cookies.get("rag_csrf")
    assert csrf
    return csrf


@pytest.fixture()
def admin_client(client: TestClient):
    csrf = login(client)
    return client, csrf
