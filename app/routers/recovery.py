"""Apple and Google sign-in, and password reset by email."""
from __future__ import annotations

import hmac
import secrets
from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import AliasChoices, BaseModel, EmailStr, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import require_client_app
from ..errors import ApiError
from ..mailer import mail_ready, send_mail
from ..models import PasswordReset, RefreshSession, SocialIdentity, User, utcnow
from ..security import adult_dob, hash_password, issue_tokens
from ..social import verify_identity
from ..timefmt import as_utc

router = APIRouter(prefix='/api/v1/auth', tags=['auth'], dependencies=[Depends(require_client_app)])

CODE_MINUTES = 15
MAX_ATTEMPTS = 5
MAX_CODES_PER_DAY = 10
NO_PASSWORD = '!'  # never matches a bcrypt hash


class SocialBody(BaseModel):
    identity_token: str = Field(
        default='', max_length=10000, validation_alias=AliasChoices('identity_token', 'id_token', 'token'),
    )
    nonce: str = Field(default='', max_length=200)
    display_name: str = Field(default='', max_length=120)
    date_of_birth: str = ''


class ResetRequestBody(BaseModel):
    email: EmailStr


class ResetConfirmBody(BaseModel):
    email: EmailStr
    code: str = Field(max_length=20)
    new_password: str = Field(min_length=8, validation_alias=AliasChoices('new_password', 'password'))


def _social(provider: str, body: SocialBody, db: Session) -> dict:
    if not body.identity_token:
        raise ApiError(422, 'validation_error', 'The identity token is missing.')
    claims = verify_identity(provider, body.identity_token, body.nonce)
    subject = str(claims['sub'])
    known = db.query(SocialIdentity).filter_by(provider=provider, subject=subject).first()
    if known is not None:
        return issue_tokens(db, db.get(User, known.user_id))
    email = str(claims.get('email') or '').strip().lower()
    if not email or str(claims.get('email_verified')).lower() != 'true':
        raise ApiError(422, 'email_required', f'Share a verified email with {provider.title()} to create an account.')
    user = db.query(User).filter(User.email == email).first()
    if user is not None and not user.email_verified:
        # Nobody proved they own this address when the account was made, so do not merge into it.
        raise ApiError(
            409, 'email_taken',
            'An account with this email already exists. Sign in with your password, or reset it first.',
        )
    if user is None:
        user = User(
            email=email,
            password_hash=NO_PASSWORD,
            display_name=body.display_name.strip() or str(claims.get('name') or '')[:120] or None,
            date_of_birth=adult_dob(body.date_of_birth) if body.date_of_birth else None,
            email_verified=True,
        )
        db.add(user)
    try:
        db.flush()
        db.add(SocialIdentity(provider=provider, subject=subject, user_id=user.id))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(409, 'sign_in_busy', 'This sign-in is already being processed. Try again.') from exc
    return issue_tokens(db, user)


@router.post('/social/apple')
def apple(body: SocialBody, db: Session = Depends(get_db)):
    return _social('apple', body, db)


@router.post('/social/google')
def google(body: SocialBody, db: Session = Depends(get_db)):
    return _social('google', body, db)


def _code_hash(user_id: str, code: str) -> str:
    return hmac.new(settings().jwt_secret.encode(), f'{user_id}:{code}'.encode(), 'sha256').hexdigest()


@router.post('/password-reset/request')
def reset_request(body: ResetRequestBody, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    if not mail_ready():
        raise ApiError(503, 'mail_unavailable', 'Password reset email is not set up yet.')
    done = {'ok': True}  # the same reply for unknown emails, so accounts cannot be discovered
    user = db.query(User).filter(User.email == body.email.lower()).first()
    if user is None:
        return done
    now = utcnow()
    row = db.get(PasswordReset, user.id)
    if row is None:
        row = PasswordReset(user_id=user.id, window_start=now, window_count=0)
        db.add(row)
    else:
        if now - as_utc(row.window_start) > timedelta(days=1):
            row.window_start, row.window_count = now, 0
        if now - as_utc(row.sent_at) < timedelta(minutes=1) or row.window_count >= MAX_CODES_PER_DAY:
            return done
    code = f'{secrets.randbelow(10**6):06d}'
    row.code_hash = _code_hash(user.id, code)
    row.expires_at = now + timedelta(minutes=CODE_MINUTES)
    row.attempts = 0
    row.sent_at = now
    row.window_count += 1
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return done
    tasks.add_task(
        send_mail, user.email, 'Your AstroShuklaJi password reset code',
        f'Your code is {code}. It works for {CODE_MINUTES} minutes.\n\n'
        'If you did not ask to reset your password, you can ignore this email.\n',
    )
    return done


@router.post('/password-reset/confirm')
def reset_confirm(body: ResetConfirmBody, db: Session = Depends(get_db)):
    wrong = ApiError(422, 'invalid_reset_code', 'This code is wrong or has expired. Ask for a new one.')
    user = db.query(User).filter(User.email == body.email.lower()).first()
    if user is None:
        raise wrong
    # Count the try first, in one statement, so parallel guesses cannot pass the cap.
    counted = (
        db.query(PasswordReset)
        .filter(
            PasswordReset.user_id == user.id, PasswordReset.code_hash != '',
            PasswordReset.attempts < MAX_ATTEMPTS, PasswordReset.expires_at > utcnow(),
        )
        .update({PasswordReset.attempts: PasswordReset.attempts + 1}, synchronize_session=False)
    )
    db.commit()
    row = db.get(PasswordReset, user.id)
    if not counted or row is None or not hmac.compare_digest(row.code_hash, _code_hash(user.id, body.code.strip())):
        raise wrong
    row.code_hash = ''
    user.password_hash = hash_password(body.new_password)
    user.email_verified = True
    db.query(RefreshSession).filter(
        RefreshSession.user_id == user.id, RefreshSession.revoked_at.is_(None),
    ).update({RefreshSession.revoked_at: utcnow()}, synchronize_session=False)
    db.commit()
    return {'ok': True}
