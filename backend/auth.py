from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
import secrets

import jwt
from fastapi import HTTPException, status

from .config import ACCESS_TOKEN_MINUTES, JWT_ALGORITHM, JWT_SECRET


ROLE_VALUES = {"terminal", "controller", "admin"}


def _utcnow() -> datetime:
    return datetime.utcnow()


def hash_password(password: str, salt: str | None = None) -> str:
    s = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), s.encode("utf-8"), 200_000)
    return f"{s}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, digest_hex = stored.split("$", 1)
    except ValueError:
        return False
    check = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 200_000).hex()
    return hmac.compare_digest(check, digest_hex)


def create_access_token(user_id: int, username: str, role: str, allowed_channels: list[int], jti: str) -> tuple[str, datetime]:
    if role not in ROLE_VALUES:
        raise ValueError("invalid role")

    now_epoch = int(datetime.now(timezone.utc).timestamp())
    exp_epoch = now_epoch + (ACCESS_TOKEN_MINUTES * 60)
    exp = datetime.utcfromtimestamp(exp_epoch)
    payload = {
        "sub": str(user_id),
        "username": username,
        "role": role,
        "channels": allowed_channels,
        "jti": jti,
        "iat": now_epoch,
        "exp": exp_epoch,
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM), exp


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as ex:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="token expired") from ex
    except jwt.PyJWTError as ex:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid token") from ex


def extract_bearer_token(authorization: str | None) -> str:
    if not authorization:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="missing authorization header")
    prefix = "bearer "
    if not authorization.lower().startswith(prefix):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid authorization header")
    token = authorization[len(prefix):].strip()
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="missing bearer token")
    return token


def random_jti() -> str:
    return secrets.token_urlsafe(24)
