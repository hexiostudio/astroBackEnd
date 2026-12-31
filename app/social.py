"""Check Apple and Google identity tokens against the provider's published keys."""
from __future__ import annotations

import hashlib
import hmac
import logging
from functools import lru_cache

import jwt

from .config import settings
from .errors import ApiError

log = logging.getLogger(__name__)

PROVIDERS = {
    'apple': ('https://appleid.apple.com/auth/keys', ['https://appleid.apple.com']),
    'google': ('https://www.googleapis.com/oauth2/v3/certs', ['https://accounts.google.com', 'accounts.google.com']),
}


@lru_cache
def _keys(provider: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(PROVIDERS[provider][0], timeout=10)


def signing_key(provider: str, token: str):
    return _keys(provider).get_signing_key_from_jwt(token).key


def verify_identity(provider: str, token: str, nonce: str = '') -> dict:
    cfg = settings()
    audiences = [cfg.apple_bundle_id] if provider == 'apple' else [
        item.strip() for item in cfg.google_client_ids.split(',') if item.strip()
    ]
    if not audiences:
        raise ApiError(503, 'social_unavailable', f'{provider.title()} sign-in is not set up yet.')
    try:
        claims = jwt.decode(
            token, signing_key(provider, token), algorithms=['RS256'], audience=audiences,
            issuer=PROVIDERS[provider][1], leeway=30, options={'require': ['exp', 'iat', 'sub', 'aud', 'iss']},
        )
    except jwt.PyJWKClientConnectionError as exc:
        log.error('%s sign-in keys could not be loaded', provider)
        raise ApiError(503, 'social_unavailable', f'{provider.title()} could not be reached. Try again.') from exc
    except jwt.PyJWTError as exc:
        raise ApiError(422, 'invalid_identity_token', f'{provider.title()} sign-in could not be verified.') from exc
    claimed = str(claims.get('nonce') or '')
    # Google's iOS library can add a nonce the app never sees, so only Apple tokens need it sent.
    if nonce or (provider == 'apple' and claimed):
        # The app sends the raw nonce. Apple is given its SHA-256, Google the raw value.
        # Never accept the claim itself for Apple: anyone holding the token can read it.
        expected = hashlib.sha256(nonce.encode()).hexdigest() if provider == 'apple' else nonce
        if not nonce or not hmac.compare_digest(claimed.encode(), expected.encode()):
            raise ApiError(422, 'invalid_identity_token', f'{provider.title()} sign-in could not be verified.')
    return claims
