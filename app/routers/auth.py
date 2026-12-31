from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import require_client_app
from ..errors import ApiError
from ..models import User
from ..security import hash_password, issue_tokens, rotate_refresh, revoke_refresh, verify_password

router = APIRouter(prefix='/api/v1/auth', tags=['auth'])


class RegisterBody(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    display_name: str = ''
    date_of_birth: str
    birth_place: str = ''
    birth_time: str = ''
    time_unknown: bool = False
    latitude: float | None = None
    longitude: float | None = None
    timezone_name: str = ''
    place_id: str = ''


class LoginBody(BaseModel):
    email: EmailStr
    password: str


class RefreshBody(BaseModel):
    refresh_token: str


def _dob(value: str) -> date:
    try:
        dob = date.fromisoformat(value)
    except ValueError as exc:
        raise ApiError(422, 'validation_error', 'Some fields are invalid.', {'date_of_birth': 'Use YYYY-MM-DD.'}) from exc
    today = datetime.now(timezone.utc).date()
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    if age < 18:
        raise ApiError(422, 'underage', 'You must be 18 or older to use this app.')
    return dob


@router.post('/register')
def register(body: RegisterBody, db: Session = Depends(get_db), _app: str = Depends(require_client_app)):
    email = body.email.lower()
    if db.query(User).filter(User.email == email).first():
        raise ApiError(409, 'email_taken', 'An account with this email already exists.')
    user = User(
        email=email,
        password_hash=hash_password(body.password),
        display_name=body.display_name.strip() or None,
        date_of_birth=_dob(body.date_of_birth),
        email_verified=False,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    if body.birth_place.strip():
        from ..models import Kundali
        from .kundali import save_chart
        try:
            save_chart(db, user, {
                'date_of_birth': body.date_of_birth,
                'place': body.birth_place,
                'birth_time': body.birth_time,
                'time_unknown': body.time_unknown,
                'latitude': body.latitude,
                'longitude': body.longitude,
                'timezone_name': body.timezone_name,
                'place_id': body.place_id,
            })
        except ApiError:
            db.rollback()
            existing = db.query(Kundali).filter(Kundali.user_id == user.id).first()
            if existing is not None:
                db.delete(existing)
            stored = db.get(User, user.id)
            if stored is not None:
                db.delete(stored)
            db.commit()
            raise
    return issue_tokens(db, user)


@router.post('/login')
def login(body: LoginBody, db: Session = Depends(get_db), _app: str = Depends(require_client_app)):
    user = db.query(User).filter(User.email == body.email.lower()).first()
    if user is None or not verify_password(body.password, user.password_hash):
        raise ApiError(401, 'invalid_credentials', 'Email or password is incorrect.')
    return issue_tokens(db, user)


@router.post('/refresh')
def refresh(body: RefreshBody, db: Session = Depends(get_db), _app: str = Depends(require_client_app)):
    return rotate_refresh(db, body.refresh_token)


@router.post('/logout')
def logout(
    db: Session = Depends(get_db),
    _app: str = Depends(require_client_app),
    authorization: str | None = Header(default=None),
):
    del authorization
    return {'ok': True}


@router.post('/logout-all')
def logout_all(db: Session = Depends(get_db), _app: str = Depends(require_client_app)):
    del db, _app
    return {'ok': True}
