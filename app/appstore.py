"""Check App Store signed data offline and keep the latest subscription state.

Apple signs every transaction (JWS, ES256) with a certificate chain that ends in its own root.
Checking that chain proves the purchase, so no App Store Connect key is needed.
"""
from __future__ import annotations

import base64
import hashlib
from datetime import datetime, timezone

import jwt
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.orm import Session

from .config import settings
from .errors import ApiError
from .models import Purchase, User, utcnow
from .timefmt import as_utc, iso_utc

# Apple Root CA - G3, from https://www.apple.com/certificateauthority/
APPLE_ROOT_SHA256 = '63343abfb89a6a03ebb57e9b3f5fa7be7c4f5c756f3017b3a8c488c3653e9179'
APPLE_LEAF_OID = x509.ObjectIdentifier('1.2.840.113635.100.6.11.1')
APPLE_INTERMEDIATE_OID = x509.ObjectIdentifier('1.2.840.113635.100.6.2.1')


def _invalid(message: str = 'This purchase could not be verified with Apple.') -> ApiError:
    return ApiError(422, 'invalid_purchase', message)


def _moment(value) -> datetime:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _invalid()
    try:
        return datetime.fromtimestamp(value / 1000, timezone.utc)
    except (OverflowError, OSError, ValueError) as exc:
        raise _invalid() from exc


def decode_signed(token: str) -> dict:
    """Return the payload of an Apple JWS, or raise when the signature is not Apple's."""
    try:
        header = jwt.get_unverified_header(token)
        chain = header.get('x5c')
        if header.get('alg') != 'ES256' or not isinstance(chain, list) or len(chain) != 3:
            raise _invalid()
        raw = [base64.b64decode(item, validate=True) for item in chain]
        if hashlib.sha256(raw[2]).hexdigest() != APPLE_ROOT_SHA256:
            raise _invalid()
        leaf, intermediate, root = (x509.load_der_x509_certificate(item) for item in raw)
        leaf.verify_directly_issued_by(intermediate)
        intermediate.verify_directly_issued_by(root)
        leaf.extensions.get_extension_for_oid(APPLE_LEAF_OID)
        intermediate.extensions.get_extension_for_oid(APPLE_INTERMEDIATE_OID)
        key = leaf.public_key()
        if not isinstance(key, ec.EllipticCurvePublicKey):
            raise _invalid()
        payload = jwt.decode(
            token, key, algorithms=['ES256'],
            options={'verify_aud': False, 'verify_iss': False, 'verify_exp': False, 'verify_iat': False},
        )
    except (jwt.PyJWTError, InvalidSignature, x509.ExtensionNotFound, x509.DuplicateExtension, ValueError, TypeError) as exc:
        raise _invalid() from exc
    # The chain has to be valid when Apple signed, not now: certificates rotate, receipts stay.
    signed = _moment(payload.get('signedDate'))
    if any(not cert.not_valid_before_utc <= signed <= cert.not_valid_after_utc for cert in (leaf, intermediate, root)):
        raise _invalid()
    return payload


def decode_transaction(token: str) -> dict:
    payload = decode_signed(token)
    products = {item.strip() for item in settings().subscription_product_ids.split(',')}
    if payload.get('bundleId') != settings().apple_bundle_id:
        raise _invalid('This purchase belongs to another app.')
    if payload.get('productId') not in products:
        raise _invalid('This purchase is not an AstroShuklaJi subscription.')
    if not payload.get('transactionId') or not payload.get('originalTransactionId'):
        raise _invalid()
    _moment(payload.get('purchaseDate'))
    _moment(payload.get('expiresDate'))
    return payload


def store_transaction(db: Session, tx: dict, user: User | None, *, transfer: bool = False) -> Purchase | None:
    """Save a verified transaction. Without a user, only an already claimed subscription is updated."""
    original_id = str(tx['originalTransactionId'])
    row = db.get(Purchase, original_id)
    if row is None and user is None:
        return None
    if row is not None and user is not None and row.user_id != user.id:
        if not transfer:
            raise ApiError(
                409, 'purchase_in_use',
                'This subscription is linked to another account. Use Restore Purchases to move it here.',
            )
        row.user_id = user.id
    purchased, signed = _moment(tx['purchaseDate']), _moment(tx['signedDate'])
    transaction_id = str(tx['transactionId'])
    if row is None:
        row = Purchase(original_transaction_id=original_id, user_id=user.id)
        db.add(row)
    elif transaction_id == row.transaction_id:
        if signed < as_utc(row.signed_at):
            return row  # an older copy, for example one signed before a refund
    elif purchased <= as_utc(row.purchased_at):
        return row  # an earlier renewal period
    else:
        row.auto_renew = True
    row.transaction_id = transaction_id
    row.product_id = tx['productId']
    row.environment = str(tx.get('environment') or '')[:20]
    row.purchased_at = purchased
    row.expires_at = _moment(tx['expiresDate'])
    row.signed_at = signed
    row.revoked = tx.get('revocationDate') is not None
    return row


def store_renewal(row: Purchase, token: str) -> None:
    info = decode_signed(token)
    if str(info.get('originalTransactionId')) != row.original_transaction_id:
        raise _invalid()
    signed = _moment(info['signedDate'])
    if row.renewal_signed_at is None or signed >= as_utc(row.renewal_signed_at):
        row.auto_renew = info.get('autoRenewStatus') == 1
        row.renewal_signed_at = signed


def subscription_payload(db: Session, user: User) -> dict:
    row = (
        db.query(Purchase)
        .filter(Purchase.user_id == user.id, Purchase.revoked.is_(False), Purchase.expires_at > utcnow())
        .order_by(Purchase.expires_at.desc())
        .first()
    )
    return {
        'product': settings().product_id,
        'status': 'active',
        'can_generate': True,
        'plan_id': row.product_id if row else 'free',
        'valid_until': iso_utc(as_utc(row.expires_at).replace(microsecond=0)) if row else None,
        'auto_renew': bool(row.auto_renew) if row else False,
    }
