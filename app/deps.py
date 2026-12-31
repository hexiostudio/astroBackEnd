from fastapi import Depends, Header
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .errors import ApiError
from .models import User
from .security import decode_access

ALLOWED_APPS = {'astroshuklaji-android', 'astroshuklaji-ios'}


def require_client_app(x_client_app: str | None = Header(default=None, alias='X-Client-App')) -> str:
    app_id = (x_client_app or '').strip()
    if app_id not in ALLOWED_APPS:
        raise ApiError(400, 'invalid_client_app', 'X-Client-App must be astroshuklaji-android or astroshuklaji-ios.')
    return app_id


def current_user(
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
    _app: str = Depends(require_client_app),
) -> User:
    if not authorization or not authorization.lower().startswith('bearer '):
        raise ApiError(401, 'token_expired', 'Sign in required.')
    user_id = decode_access(authorization.split(' ', 1)[1].strip())
    user = db.get(User, user_id)
    if user is None:
        raise ApiError(401, 'token_expired', 'Sign in required.')
    return user


def require_product(product: str) -> str:
    if product != settings().product_id:
        raise ApiError(404, 'not_found', 'Unknown product.')
    return product
