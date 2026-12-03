from __future__ import annotations

import hashlib
import re
import secrets
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Callable

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import get_db
from .models import AuthSession, User, utcnow


password_hasher = PasswordHasher(
    time_cost=2,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
)


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(hash_value: str, password: str) -> bool:
    try:
        return password_hasher.verify(hash_value, password)
    except (VerifyMismatchError, ValueError):
        return False


def password_needs_rehash(hash_value: str) -> bool:
    try:
        return password_hasher.check_needs_rehash(hash_value)
    except ValueError:
        return True


def new_session_token() -> str:
    return secrets.token_urlsafe(48)


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def session_expiry(hours: int) -> datetime:
    return utcnow() + timedelta(hours=hours)


def validate_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if not origin:
        return
    allowed = {
        f"http://{request.url.hostname}:{request.url.port or 80}",
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    }
    if origin.rstrip("/") not in {entry.rstrip("/") for entry in allowed}:
        raise HTTPException(status_code=403, detail="请求来源不受信任")


def require_csrf(
    request: Request,
) -> None:
    validate_origin(request)
    x_csrf_token = request.headers.get("X-CSRF-Token")
    session_token = request.cookies.get("rag_session")
    if not session_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="请先登录")
    csrf_cookie = request.cookies.get("rag_csrf")
    if not csrf_cookie or not x_csrf_token:
        raise HTTPException(status_code=403, detail="缺少安全校验令牌")
    if not secrets.compare_digest(csrf_cookie, x_csrf_token):
        raise HTTPException(status_code=403, detail="安全校验失败，请刷新页面后重试")


def get_current_auth_session(request: Request, db: Session) -> tuple[User, AuthSession]:
    token = request.cookies.get("rag_session")
    if not token:
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录")
    auth = db.scalar(
        select(AuthSession).where(AuthSession.token_hash == token_digest(token))
    )
    if not auth or auth.expires_at <= utcnow():
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录")
    user = db.get(User, auth.user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=403, detail="账号已被停用")
    auth.last_seen_at = utcnow()
    return user, auth


def get_current_user(
    request: Request, db: Session = Depends(get_db)
) -> User:
    user, _ = get_current_auth_session(request, db)
    return user


def get_current_user_with_csrf(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        require_csrf(request)
    return get_current_user(request, db)


def require_admin(user: User = Depends(get_current_user_with_csrf)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="仅管理员可以执行此操作")
    return user


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._events: dict[str, list[float]] = {}
        self._lock = Lock()

    def check(self, key: str, limit: int, window_seconds: int = 60) -> bool:
        now = datetime.now(UTC).timestamp()
        cutoff = now - window_seconds
        with self._lock:
            values = [item for item in self._events.get(key, []) if item > cutoff]
            if len(values) >= limit:
                self._events[key] = values
                return False
            values.append(now)
            self._events[key] = values
            if len(self._events) > 10_000:
                self._events = {
                    item_key: item_values
                    for item_key, item_values in self._events.items()
                    if item_values and item_values[-1] > cutoff
                }
            return True

    def clear(self) -> None:
        with self._lock:
            self._events.clear()


rate_limiter = SlidingWindowLimiter()


def check_rate_limit(user: User, limit: int, scope: str = "general") -> None:
    if not rate_limiter.check(f"{scope}:{user.id}", limit):
        raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试")


def sanitize_filename(value: str) -> str:
    value = value.replace("\\", "_").replace("/", "_").strip()
    value = re.sub(r"[\x00-\x1f<>:\"|?*]", "_", value)
    return value[:180] or "document"
