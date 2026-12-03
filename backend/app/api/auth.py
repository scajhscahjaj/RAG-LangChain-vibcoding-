from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import AuthSession, User, utcnow
from ..schemas import LoginRequest, PasswordChangeRequest, RegisterRequest, UserPublic
from ..security import (
    check_rate_limit,
    get_current_user,
    get_current_user_with_csrf,
    hash_password,
    new_csrf_token,
    new_session_token,
    password_needs_rehash,
    rate_limiter,
    require_csrf,
    session_expiry,
    token_digest,
    validate_origin,
    verify_password,
)
from ..services.audit import write_audit


router = APIRouter(prefix="/auth", tags=["认证"])
settings = get_settings()


def _set_login_cookies(response: Response, session_token: str, csrf_token: str) -> None:
    response.set_cookie(
        "rag_session",
        session_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        "rag_csrf",
        csrf_token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def _clear_login_cookies(response: Response) -> None:
    response.delete_cookie("rag_session", path="/")
    response.delete_cookie("rag_csrf", path="/")


@router.post("/register", response_model=UserPublic, status_code=201)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    validate_origin(request)
    client_key = request.client.host if request.client else "unknown"
    if not rate_limiter.check(f"register:{client_key}", 5):
        raise HTTPException(status_code=429, detail="注册请求过于频繁，请稍后再试")
    exists = db.scalar(select(User).where(User.username == payload.username))
    if exists:
        raise HTTPException(status_code=409, detail="用户名已存在")
    user = User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        role="user",
        daily_token_budget=settings.default_daily_token_budget,
    )
    db.add(user)
    db.flush()
    write_audit(
        db,
        action="user.register",
        user_id=user.id,
        entity_type="user",
        entity_id=user.id,
        ip_address=client_key,
    )
    db.commit()
    db.refresh(user)
    return user


@router.post("/login", response_model=UserPublic)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    validate_origin(request)
    client_key = request.client.host if request.client else "unknown"
    if not rate_limiter.check(f"login:{client_key}:{payload.username}", 8):
        raise HTTPException(status_code=429, detail="登录尝试过于频繁，请稍后再试")
    user = db.scalar(select(User).where(User.username == payload.username))
    if not user or not verify_password(user.password_hash, payload.password):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="账号已被停用")
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
    session_token = new_session_token()
    csrf_token = new_csrf_token()
    auth_session = AuthSession(
        user_id=user.id,
        token_hash=token_digest(session_token),
        csrf_token=csrf_token,
        expires_at=session_expiry(settings.session_ttl_hours),
        user_agent=(request.headers.get("user-agent") or "")[:255],
        ip_address=client_key,
    )
    db.add(auth_session)
    # Garbage-collect old expired sessions opportunistically.
    db.execute(delete(AuthSession).where(AuthSession.expires_at < utcnow() - timedelta(days=1)))
    db.commit()
    _set_login_cookies(response, session_token, csrf_token)
    return user


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    user: User = Depends(get_current_user_with_csrf),
    db: Session = Depends(get_db),
):
    session_token = request.cookies.get("rag_session")
    if session_token:
        db.execute(
            delete(AuthSession).where(
                AuthSession.token_hash == token_digest(session_token)
            )
        )
        db.commit()
    _clear_login_cookies(response)
    response.status_code = 204
    return response


@router.get("/me", response_model=UserPublic)
def me(user: User = Depends(get_current_user)):
    return user


@router.patch("/password", status_code=204)
def change_password(
    payload: PasswordChangeRequest,
    request: Request,
    response: Response,
    user: User = Depends(get_current_user_with_csrf),
    db: Session = Depends(get_db),
):
    if not verify_password(user.password_hash, payload.current_password):
        raise HTTPException(status_code=400, detail="当前密码不正确")
    if payload.current_password == payload.new_password:
        raise HTTPException(status_code=400, detail="新密码不能与当前密码相同")
    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    write_audit(
        db,
        action="user.change_password",
        user_id=user.id,
        entity_type="user",
        entity_id=user.id,
        ip_address=request.client.host if request.client else "",
    )
    db.commit()
    _clear_login_cookies(response)
    response.status_code = 204
    return response


@router.get("/csrf")
def csrf_info(user: User = Depends(get_current_user)):
    return {"ok": True, "user_id": user.id}
