from __future__ import annotations

import hashlib
import secrets
from datetime import date, datetime, timedelta, timezone

import bcrypt
import jwt
from sqlalchemy.orm import Session

from .config import settings
from .errors import ApiError
from .models import RefreshSession, User, utcnow


def adult_dob(value: str) -> date:
    try:
        dob = date.fromisoformat(value)
    except ValueError as exc:
        raise ApiError(422, 'validation_error', 'Some fields are invalid.', {'date_of_birth': 'Use YYYY-MM-DD.'}) from exc
    today = datetime.now(timezone.utc).date()
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    if age < 18:
        raise ApiError(422, 'underage', 'You must be 18 or older to use this app.')
    return dob


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_tokens(db: Session, user: User) -> dict:
    cfg = settings()
    now = datetime.now(timezone.utc)
    access = jwt.encode(
        {
            'sub': user.id,
            'typ': 'access',
            'exp': now + timedelta(minutes=cfg.jwt_access_minutes),
            'iat': now,
        },
        cfg.jwt_secret,
        algorithm='HS256',
    )
    refresh = secrets.token_urlsafe(48)
    db.add(RefreshSession(
        user_id=user.id,
        token_hash=hash_token(refresh),
        expires_at=now + timedelta(days=cfg.jwt_refresh_days),
    ))
    db.commit()
    return {
        'access_token': access,
        'refresh_token': refresh,
        'token_type': 'Bearer',
        'expires_in': cfg.jwt_access_minutes * 60,
        'user': user_payload(user),
    }


def user_payload(user: User) -> dict:
    dob = user.date_of_birth.isoformat() if user.date_of_birth else None
    return {
        'id': user.id,
        'email': user.email,
        'display_name': user.display_name,
        'gender': user.gender,
        'date_of_birth': dob,
        'email_verified': user.email_verified,
    }


def decode_access(token: str) -> str:
    try:
        payload = jwt.decode(token, settings().jwt_secret, algorithms=['HS256'])
    except jwt.PyJWTError as exc:
        raise ApiError(401, 'token_expired', 'Sign in required.') from exc
    if payload.get('typ') != 'access' or not payload.get('sub'):
        raise ApiError(401, 'token_expired', 'Sign in required.')
    return str(payload['sub'])


def rotate_refresh(db: Session, refresh_token: str) -> dict:
    row = db.query(RefreshSession).filter(RefreshSession.token_hash == hash_token(refresh_token)).first()
    now = utcnow()
    if row is None or row.revoked_at is not None:
        raise ApiError(401, 'invalid_refresh', 'Your session ended. Sign in again.')
    expires = row.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires <= now:
        raise ApiError(401, 'invalid_refresh', 'Your session ended. Sign in again.')
    row.revoked_at = now
    user = db.get(User, row.user_id)
    if user is None:
        raise ApiError(401, 'invalid_refresh', 'Your session ended. Sign in again.')
    return issue_tokens(db, user)


def revoke_refresh(db: Session, refresh_token: str | None) -> None:
    if not refresh_token:
        return
    row = db.query(RefreshSession).filter(RefreshSession.token_hash == hash_token(refresh_token)).first()
    if row and row.revoked_at is None:
        row.revoked_at = utcnow()
        db.commit()
