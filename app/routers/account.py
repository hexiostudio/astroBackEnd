from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..appstore import subscription_payload
from ..config import settings
from ..db import get_db
from ..deps import current_user, require_product
from ..models import User
from ..timefmt import month_start
from ..usage import messages_used

router = APIRouter(prefix='/api/v1/products/{product}', tags=['account'])


@router.get('/credits')
def credits(product: str, _user: User = Depends(current_user)):
    require_product(product)
    return {'product': settings().product_id, 'available': 1000, 'reserved': 0}


@router.get('/subscription')
def subscription(product: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_product(product)
    return subscription_payload(db, user)


@router.get('/usage')
def usage(product: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_product(product)
    used = messages_used(db, user)
    limit = settings().monthly_message_limit
    return {
        'period_start': month_start().date().isoformat(),
        'messages': {'limit': limit, 'used': used, 'remaining': max(limit - used, 0)},
        'voice_minutes': {'limit': 0, 'used': 0, 'remaining': 0},
        'companions': {'limit': 15, 'used': 0, 'remaining': 15},
    }
