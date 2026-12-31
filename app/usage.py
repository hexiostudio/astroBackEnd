from sqlalchemy.orm import Session

from .config import settings
from .errors import ApiError
from .models import Answer, User
from .timefmt import month_start


def messages_used(db: Session, user: User) -> int:
    return db.query(Answer).filter(Answer.user_id == user.id, Answer.created_at >= month_start()).count()


def require_message_quota(db: Session, user: User) -> None:
    limit = settings().monthly_message_limit
    if messages_used(db, user) >= limit:
        raise ApiError(429, 'limit_reached', f'You have used all {limit} messages for this month.')
