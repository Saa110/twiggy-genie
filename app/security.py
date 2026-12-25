import hashlib
import secrets
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Token, User, now

_hasher = PasswordHasher()
_DUMMY_HASH = _hasher.hash("no such user")
LIFETIME = {"session": timedelta(days=14), "mcp": timedelta(days=90), "eval": timedelta(days=7)}


def new_id() -> str:
    return secrets.token_hex(12)


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    """Always does one hash comparison, so timing does not reveal which emails exist."""
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and bool(password_hash)
    except (VerificationError, InvalidHashError):
        return False


def issue_token(db: Session, user_id: str, kind: str, label: str = "") -> tuple[str, Token]:
    """Return the plain token (shown once) and its stored row."""
    plain = f"twg_{kind}_{secrets.token_urlsafe(32)}"
    row = Token(
        id=new_id(), token_hash=sha256(plain), user_id=user_id, kind=kind, label=label[:60],
        expires_at=now() + LIFETIME[kind],
    )  # fmt: skip
    db.add(row)
    return plain, row


def user_for_token(db: Session, plain: str | None) -> User | None:
    if not plain:
        return None
    return db.scalar(
        select(User)
        .join(Token, Token.user_id == User.id)
        .where(Token.token_hash == sha256(plain), Token.expires_at > now())
    )
