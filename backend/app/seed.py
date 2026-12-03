from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import User
from .security import hash_password


def seed_default_admin(db: Session) -> bool:
    settings = get_settings()
    admin = db.scalar(select(User).where(User.username == "admin"))
    if admin:
        return False
    admin = User(
        username="admin",
        password_hash=hash_password("123456"),
        role="admin",
        is_active=True,
        must_change_password=True,
        daily_token_budget=settings.default_daily_token_budget,
    )
    db.add(admin)
    db.commit()
    return True
