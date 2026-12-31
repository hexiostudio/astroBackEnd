from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user
from ..models import (
    Answer, Conversation, Kundali, Message, PasswordReset, Purchase, RefreshSession, SocialIdentity, User,
)
from ..security import adult_dob, user_payload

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
        user.date_of_birth = adult_dob(body.date_of_birth)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user_payload(user)


@router.delete('/me', status_code=204)
def delete_me(db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Delete the account and everything stored for it. An App Store subscription is cancelled in the App Store."""
    chats = db.query(Conversation.id).filter(Conversation.user_id == user.id)
    db.query(Message).filter(Message.conversation_id.in_(chats)).delete(synchronize_session=False)
    for model in (Answer, Purchase, SocialIdentity, PasswordReset, RefreshSession, Kundali, Conversation):
        db.query(model).filter(model.user_id == user.id).delete(synchronize_session=False)
    db.query(User).filter(User.id == user.id).delete(synchronize_session=False)
    db.commit()
    return Response(status_code=204)
