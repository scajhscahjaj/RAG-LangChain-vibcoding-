from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas import PasswordChangeRequest, RegisterRequest
from app.security import (
    SlidingWindowLimiter,
    hash_password,
    sanitize_filename,
    token_digest,
    verify_password,
)


def test_password_hash_accepts_only_the_original_password():
    password_hash = hash_password("correct-password")

    assert password_hash != "correct-password"
    assert password_hash.startswith("$argon2")
    assert verify_password(password_hash, "correct-password") is True
    assert verify_password(password_hash, "wrong-password") is False
    assert verify_password("not-a-valid-hash", "correct-password") is False


def test_token_digest_is_stable_and_does_not_expose_token():
    token = "sensitive-session-token"

    first = token_digest(token)
    second = token_digest(token)

    assert first == second
    assert len(first) == 64
    assert token not in first
    assert token_digest("another-token") != first


def test_filename_sanitizer_removes_paths_and_illegal_characters():
    sanitized = sanitize_filename("../../商品资料:保修?政策*.md")

    assert "/" not in sanitized
    assert "\\" not in sanitized
    assert ":" not in sanitized
    assert "?" not in sanitized
    assert "*" not in sanitized
    assert sanitized.endswith(".md")


def test_filename_sanitizer_has_safe_empty_fallback():
    assert sanitize_filename("   ") == "document"


def test_rate_limiter_rejects_requests_over_the_limit():
    limiter = SlidingWindowLimiter()

    assert limiter.check("user-1", limit=2) is True
    assert limiter.check("user-1", limit=2) is True
    assert limiter.check("user-1", limit=2) is False
    assert limiter.check("user-2", limit=2) is True

    limiter.clear()
    assert limiter.check("user-1", limit=2) is True


@pytest.mark.parametrize("username", ["ab", "bad name", "bad/name", "bad-name"])
def test_registration_rejects_invalid_usernames(username):
    with pytest.raises(ValidationError):
        RegisterRequest(username=username, password="secure-pass-123")


def test_password_change_requires_a_long_enough_new_password():
    with pytest.raises(ValidationError):
        PasswordChangeRequest(current_password="old-password", new_password="short")
