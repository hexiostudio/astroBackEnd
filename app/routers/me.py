from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user
from ..errors import ApiError
from ..models import User
from ..security import user_payload

router = APIRouter(prefix='/api/v1', tags=['me'])


class MePatch(BaseModel):
    display_name: str | None = None
    date_of_birth: str | None = None
    gender: str | None = None


@router.get('/me')
def me(user: User = Depends(current_user)):
    return user_payload(user)


@router.patch('/me')
def patch_me(body: MePatch, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if body.display_name is not None:
        user.display_name = body.display_name.strip() or None
    if body.gender is not None:
        user.gender = body.gender
    if body.date_of_birth:
        try:
            user.date_of_birth = date.fromisoformat(body.date_of_birth)
        except ValueError as exc:
            raise ApiError(422, 'validation_error', 'Some fields are invalid.', {'date_of_birth': 'Use YYYY-MM-DD.'}) from exc
    db.add(user)
    db.commit()
    db.refresh(user)
    return user_payload(user)
