from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import current_user, require_product
from ..models import Message, User

router = APIRouter(prefix='/api/v1/products/{product}', tags=['account'])


@router.get('/credits')
def credits(product: str, _user: User = Depends(current_user)):
    require_product(product)
    return {'product': settings().product_id, 'available': 1000, 'reserved': 0}


@router.get('/subscription')
def subscription(product: str, _user: User = Depends(current_user)):
    require_product(product)
    return {
        'product': settings().product_id,
        'status': 'active',
        'can_generate': True,
        'plan_id': 'free',
        'valid_until': None,
        'auto_renew': False,
    }


@router.get('/usage')
def usage(product: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_product(product)
    from ..models import Conversation
    used = (
        db.query(Message)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .filter(Conversation.user_id == user.id, Message.author == 'user')
        .count()
    )
    limit = 500
    start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return {
        'period_start': start.date().isoformat(),
        'messages': {'limit': limit, 'used': used, 'remaining': max(limit - used, 0)},
        'voice_minutes': {'limit': 0, 'used': 0, 'remaining': 0},
        'companions': {'limit': 15, 'used': 0, 'remaining': 15},
    }
