from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import MAX_BCRYPT_BYTES, hash_password
from app.database.session import SessionLocal
from app.models.user import User
from app.users.service import get_user_by_email, normalize_email

logger = logging.getLogger(__name__)


def seed_admin_user(db: Session, settings: Settings) -> User | None:
    """Create or promote the configured admin account using server-side env vars.

    Returns None when ADMIN_EMAIL / ADMIN_PASSWORD are not configured.
    Never uses hardcoded default credentials.
    """
    if not settings.admin_email or not settings.admin_password:
        logger.info("Admin seed skipped: ADMIN_EMAIL / ADMIN_PASSWORD not configured.")
        return None

    email = normalize_email(settings.admin_email)
    password = settings.admin_password
    if len(password) < 8:
        raise ValueError("ADMIN_PASSWORD must be at least 8 characters long.")
    if len(password.encode("utf-8")) > MAX_BCRYPT_BYTES:
        raise ValueError(f"ADMIN_PASSWORD must not exceed {MAX_BCRYPT_BYTES} UTF-8 bytes.")

    existing = get_user_by_email(db, email)
    if existing is not None:
        if existing.role != "admin":
            existing.role = "admin"
            db.commit()
            db.refresh(existing)
            logger.info("Promoted existing user %s to admin role.", email)
        else:
            logger.info("Admin user %s already exists; leaving unchanged.", email)
        return existing

    admin = User(
        email=email,
        name=settings.admin_name.strip() or "KrikBuzz Admin",
        password_hash=hash_password(password),
        role="admin",
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)
    logger.info("Seeded admin user %s.", email)
    return admin


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = get_settings()
    with SessionLocal() as db:
        seed_admin_user(db, settings)


if __name__ == "__main__":
    main()
