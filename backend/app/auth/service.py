from __future__ import annotations

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.schemas.auth import LoginRequest, SignupRequest
from app.users.service import get_user_by_email, normalize_email


class EmailAlreadyExistsError(Exception):
    """Raised when attempting to register with an already-used email address."""


class InvalidCredentialsError(Exception):
    """Raised when login email or password does not match any account."""


def register_user(
    db: Session,
    payload: SignupRequest,
    settings: Settings,
) -> tuple[str, User]:
    """Register a new user account forced to the 'fan' role."""
    email = normalize_email(str(payload.email))
    if get_user_by_email(db, email) is not None:
        raise EmailAlreadyExistsError("An account with this email already exists.")

    user = User(
        email=email,
        name=payload.name,
        password_hash=hash_password(payload.password),
        role="fan",  # Server-enforced; never trust client-supplied roles.
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise EmailAlreadyExistsError(
            "An account with this email already exists."
        ) from exc

    db.refresh(user)
    token = create_access_token(subject=user.id, role=user.role, settings=settings)
    return token, user


def authenticate_user(
    db: Session,
    payload: LoginRequest,
    settings: Settings,
) -> tuple[str, User]:
    """Authenticate an existing user by email and password."""
    email = normalize_email(str(payload.email))
    user = get_user_by_email(db, email)
    if user is None or not verify_password(payload.password, user.password_hash):
        raise InvalidCredentialsError("Invalid email or password.")

    token = create_access_token(subject=user.id, role=user.role, settings=settings)
    return token, user
