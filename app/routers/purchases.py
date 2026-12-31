from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..appstore import decode_signed, decode_transaction, store_renewal, store_transaction, subscription_payload
from ..config import settings
from ..db import get_db
from ..deps import current_user, require_product
from ..errors import ApiError
from ..models import User

router = APIRouter(prefix='/api/v1', tags=['purchases'])


class PurchaseBody(BaseModel):
    """The app also sends ids and dates. They are ignored: only what Apple signed is trusted."""

    platform: str = 'ios'
    signed_transaction: str = Field(default='', max_length=20000)


class RestoreBody(BaseModel):
    purchases: list[PurchaseBody] = Field(default_factory=list, max_length=100)


class NotificationBody(BaseModel):
    signedPayload: str = Field(max_length=100000)


def _transaction(body: PurchaseBody) -> dict:
    if body.platform.lower() != 'ios':
        raise ApiError(422, 'unsupported_platform', 'Only App Store purchases can be verified.')
    if not body.signed_transaction:
        raise ApiError(422, 'validation_error', 'The signed transaction is missing.')
    return decode_transaction(body.signed_transaction)


def _save(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(409, 'purchase_busy', 'This purchase is already being processed. Try again.') from exc


@router.post('/products/{product}/purchases/verify')
def verify(product: str, body: PurchaseBody, db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_product(product)
    store_transaction(db, _transaction(body), user)
    _save(db)
    return subscription_payload(db, user)


@router.post('/products/{product}/purchases/restore')
def restore(product: str, body: RestoreBody, db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_product(product)
    transactions, first_error = [], None
    for item in body.purchases:
        try:
            transactions.append(_transaction(item))
        except ApiError as exc:
            first_error = first_error or exc
    if first_error and not transactions:
        raise first_error
    for tx in transactions:
        store_transaction(db, tx, user, transfer=True)
        db.flush()
    _save(db)
    return subscription_payload(db, user)


@router.post('/apple/notifications')
def apple_notifications(body: NotificationBody, db: Session = Depends(get_db)):
    """App Store Server Notifications V2: renewals, refunds and auto-renew changes."""
    data = decode_signed(body.signedPayload).get('data') or {}
    if data.get('bundleId') != settings().apple_bundle_id or not data.get('signedTransactionInfo'):
        return {'ok': True}  # test pings and notices without a transaction
    row = store_transaction(db, decode_transaction(data['signedTransactionInfo']), None)
    if row is not None:
        if data.get('signedRenewalInfo'):
            store_renewal(row, data['signedRenewalInfo'])
        _save(db)
    return {'ok': True}
