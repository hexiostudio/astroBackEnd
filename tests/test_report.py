"""Cases from the 31 Dec 2026 backend error report."""

import base64
import hashlib
import time
from datetime import datetime, timedelta, timezone

import httpx
import jwt
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import NameOID

from app.config import settings
from app.errors import ApiError
from tests.conftest import HEADERS

BASE = '/api/v1/products/astroshuklaji'


def _register(client, email='seeker@example.com'):
    response = client.post('/api/v1/auth/register', headers=HEADERS, json={
        'email': email, 'password': 'LongUnique1', 'date_of_birth': '1996-08-14',
    })
    assert response.status_code == 200, response.text
    session = response.json()
    return {**HEADERS, 'Authorization': f'Bearer {session["access_token"]}'}, session


def _conversation(client, auth):
    guide = client.get(f'{BASE}/companions?kind=astrologer', headers=auth).json()['results'][0]
    started = client.post(f'{BASE}/conversations', headers=auth, json={'companion_id': guide['id']})
    return started.json()['id']


def _send(client, auth, cid, text='Namaste', key=None):
    headers = {**auth, 'Idempotency-Key': key} if key else auth
    return client.post(f'{BASE}/conversations/{cid}/messages', headers=headers, json={'text': text})


def _messages(client, auth, cid, limit=100):
    return client.get(f'{BASE}/conversations/{cid}/messages?limit={limit}', headers=auth).json()['results']


def _used(client, auth):
    return client.get(f'{BASE}/usage', headers=auth).json()['messages']['used']


def _fail(_messages):
    raise ApiError(503, 'generation_failed', 'ChatGPT rejected the request.')


# 1. Chat errors must reach the app as JSON
def test_openai_rejection_is_503(client, monkeypatch):
    from app import openai_chat

    class Rejecting(httpx.Client):
        def post(self, *args, **kwargs):
            return httpx.Response(429, json={'error': {'code': 'insufficient_quota'}})

    monkeypatch.setattr(openai_chat.httpx, 'Client', Rejecting)
    with pytest.raises(ApiError) as caught:
        openai_chat.complete([{'role': 'user', 'content': 'hi'}])
    assert caught.value.status_code == 503


# 2 and 6. Usage, retries, paging, limit
def test_unanswered_message_is_not_counted_and_retry_does_not_duplicate(client, monkeypatch):
    auth, _ = _register(client)
    cid = _conversation(client, auth)
    monkeypatch.setattr('app.routers.chat.complete', _fail)
    assert _send(client, auth, cid, key='a').status_code == 503
    assert _used(client, auth) == 0

    monkeypatch.setattr('app.routers.chat.complete', lambda messages: 'Reply to ' + messages[-1]['content'])
    first = _send(client, auth, cid, key='a').json()
    again = _send(client, auth, cid, key='a').json()
    assert first == again
    assert [m['body'] for m in _messages(client, auth, cid)].count('Namaste') == 1
    assert _used(client, auth) == 1


def test_late_retry_answers_the_original_message(client, monkeypatch):
    auth, _ = _register(client)
    cid = _conversation(client, auth)
    monkeypatch.setattr('app.routers.chat.complete', _fail)
    _send(client, auth, cid, 'first', key='a')
    monkeypatch.setattr('app.routers.chat.complete', lambda messages: 'Reply to ' + messages[-1]['content'])
    _send(client, auth, cid, 'second', key='b')
    retried = _send(client, auth, cid, 'first', key='a').json()
    assert retried['assistant_message']['body'] == 'Reply to first'
    assert _send(client, auth, cid, 'first', key='a').json() == retried


def test_clearing_chat_does_not_reset_usage(client):
    auth, _ = _register(client)
    cid = _conversation(client, auth)
    _send(client, auth, cid)
    client.post(f'{BASE}/conversations/{cid}/clear', headers=auth)
    assert _used(client, auth) == 1


def test_message_list_returns_newest_and_timestamps_have_z(client):
    auth, _ = _register(client)
    cid = _conversation(client, auth)
    _send(client, auth, cid, 'one')
    _send(client, auth, cid, 'two')
    rows = _messages(client, auth, cid, limit=2)
    assert rows[0]['body'] == 'two' and rows[1]['author'] == 'assistant'
    assert all(row['created_at'].endswith('Z') for row in rows)


def test_message_limit_is_enforced(client, monkeypatch):
    monkeypatch.setattr('app.usage.MESSAGE_LIMIT', 1)
    auth, _ = _register(client)
    cid = _conversation(client, auth)
    assert _send(client, auth, cid, key='a').status_code == 200
    blocked = _send(client, auth, cid, key='b')
    assert blocked.status_code == 429
    assert blocked.json()['code'] == 'limit_reached'
    assert _send(client, auth, cid, key='a').status_code == 200  # a replay is still allowed


# 3 and 4. Apple purchases
def _cert(name, key, issuer_name, issuer_key, oid=None, ca=False):
    now = datetime.now(timezone.utc)
    builder = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]))
        .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, issuer_name)]))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
    )
    if oid:
        builder = builder.add_extension(x509.UnrecognizedExtension(x509.ObjectIdentifier(oid), b'\x05\x00'), False)
    return builder.sign(issuer_key, hashes.SHA256())


@pytest.fixture()
def apple(monkeypatch):
    """A stand-in for Apple's certificate chain. Returns a signer for transactions."""
    root_key, mid_key, leaf_key = (ec.generate_private_key(ec.SECP256R1()) for _ in range(3))
    root = _cert('root', root_key, 'root', root_key, ca=True)
    mid = _cert('mid', mid_key, 'root', root_key, '1.2.840.113635.100.6.2.1', ca=True)
    leaf = _cert('leaf', leaf_key, 'mid', mid_key, '1.2.840.113635.100.6.11.1')
    chain = [base64.b64encode(c.public_bytes(serialization.Encoding.DER)).decode() for c in (leaf, mid, root)]
    fingerprint = hashlib.sha256(root.public_bytes(serialization.Encoding.DER)).hexdigest()
    monkeypatch.setattr('app.apple.APPLE_ROOT_SHA256', fingerprint)

    def sign(key=leaf_key, **changes):
        now_ms = int(time.time() * 1000)
        claims = {
            'bundleId': 'com.hexio.astroshuklaji', 'productId': 'com.astro.week',
            'transactionId': '2000001', 'originalTransactionId': '2000001',
            'purchaseDate': now_ms, 'expiresDate': now_ms + 7 * 86_400_000,
            'environment': 'Sandbox', **changes,
        }
        return jwt.encode(claims, key, algorithm='ES256', headers={'x5c': chain})

    return sign


def _verify(client, auth, signed):
    return client.post(f'{BASE}/purchases/verify', headers=auth, json={
        'platform': 'ios', 'product_id': 'com.astro.week', 'signed_transaction': signed,
    })


def test_verified_purchase_shows_in_subscription(client, apple):
    auth, _ = _register(client)
    assert client.get(f'{BASE}/subscription', headers=auth).json()['plan_id'] == 'free'
    response = _verify(client, auth, apple())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['plan_id'] == 'com.astro.week'
    assert body['valid_until'].endswith('Z') and body['auto_renew'] is True
    assert client.get(f'{BASE}/subscription', headers=auth).json() == body


@pytest.mark.parametrize('changes', [
    {'key': ec.generate_private_key(ec.SECP256R1())},
    {'bundleId': 'com.other.app'},
])
def test_forged_or_foreign_purchase_is_rejected(client, apple, changes):
    auth, _ = _register(client)
    response = _verify(client, auth, apple(**changes))
    assert response.status_code == 422
    assert client.get(f'{BASE}/subscription', headers=auth).json()['plan_id'] == 'free'


def test_self_signed_chain_is_rejected_against_the_real_apple_root(client, apple, monkeypatch):
    signed = apple()
    monkeypatch.undo()
    auth, _ = _register(client)
    assert _verify(client, auth, signed).status_code == 422


def test_expired_and_revoked_purchases_do_not_grant(client, apple):
    auth, _ = _register(client)
    for changes in ({'expiresDate': 1000}, {'revocationDate': 1000, 'originalTransactionId': '9', 'transactionId': '9'}):
        assert _verify(client, auth, apple(**changes)).json()['plan_id'] == 'free'


def test_purchase_cannot_be_shared_between_accounts_and_restore_works(client, apple):
    first, _ = _register(client)
    second, _ = _register(client, 'other@example.com')
    signed = apple()
    assert _verify(client, first, signed).status_code == 200
    assert _verify(client, second, signed).status_code == 409
    restored = client.post(f'{BASE}/purchases/restore', headers=first, json={
        'purchases': [{'platform': 'ios', 'product_id': 'com.astro.week', 'signed_transaction': signed}],
    })
    assert restored.json()['plan_id'] == 'com.astro.week'


# 5. Account deletion, password reset, social sign-in
def test_delete_account(client, apple):
    auth, _ = _register(client)
    cid = _conversation(client, auth)
    _send(client, auth, cid)
    signed = apple()
    _verify(client, auth, signed)
    wrong = client.request('DELETE', '/api/v1/me', headers=auth, json={'reauthentication_token': 'nope'})
    assert wrong.status_code == 401 or wrong.status_code == 403
    done = client.request('DELETE', '/api/v1/me', headers=auth, json={'reauthentication_token': 'LongUnique1'})
    assert done.status_code == 202, done.text
    assert client.get('/api/v1/me', headers=auth).status_code == 401
    again, _ = _register(client)  # the email is free again, and the purchase can be restored
    assert _verify(client, again, signed).status_code == 200


def test_password_reset(client, monkeypatch):
    sent = []
    monkeypatch.setattr(settings(), 'smtp_host', 'smtp.example.com')
    monkeypatch.setattr('app.routers.password.send_mail', lambda to, subject, body: sent.append(body))
    _, session = _register(client)
    url = '/api/v1/auth/password-reset'
    ask = lambda email: client.post(f'{url}/request', headers=HEADERS, json={'email': email})
    assert ask('nobody@example.com').json() == ask('seeker@example.com').json()
    assert len(sent) == 1
    code = next(word for word in sent[0].split() if word.strip('.').isdigit()).strip('.')
    confirm = lambda value: client.post(f'{url}/confirm', headers=HEADERS, json={
        'email': 'seeker@example.com', 'code': value, 'new_password': 'BrandNewPass2',
    })
    assert confirm('000000' if code != '000000' else '111111').status_code == 422
    assert confirm(code).status_code == 200
    assert confirm(code).status_code == 422
    login = client.post('/api/v1/auth/login', headers=HEADERS,
                        json={'email': 'seeker@example.com', 'password': 'BrandNewPass2'})
    assert login.status_code == 200
    old = client.post('/api/v1/auth/refresh', headers=HEADERS, json={'refresh_token': session['refresh_token']})
    assert old.status_code == 401


def test_password_reset_without_email_server_says_so(client, monkeypatch):
    monkeypatch.setattr(settings(), 'smtp_host', '')
    response = client.post('/api/v1/auth/password-reset/request', headers=HEADERS, json={'email': 'a@example.com'})
    assert response.status_code == 503


def test_apple_sign_in_checks_nonce_and_audience(client, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr('app.social.signing_key', lambda provider, token: key.public_key())

    def token(aud='com.hexio.astroshuklaji'):
        return jwt.encode({
            'iss': 'https://appleid.apple.com', 'aud': aud, 'sub': 'apple-1', 'email': 'new@example.com',
            'email_verified': 'true', 'exp': int(time.time()) + 600,
            'nonce': hashlib.sha256(b'raw').hexdigest(),
        }, key, algorithm='RS256')

    post = lambda body: client.post('/api/v1/auth/social/apple', headers=HEADERS, json=body)
    assert post({'id_token': token(), 'nonce': 'wrong'}).status_code == 401
    assert post({'id_token': token('com.other'), 'nonce': 'raw'}).status_code == 401
    first = post({'id_token': token(), 'nonce': 'raw'})
    assert first.status_code == 201, first.text
    second = post({'id_token': token(), 'nonce': 'raw'})
    assert second.status_code == 200
    assert second.json()['user']['id'] == first.json()['user']['id']

    auth = {**HEADERS, 'Authorization': f'Bearer {second.json()["access_token"]}'}
    done = client.request('DELETE', '/api/v1/me', headers=auth,
                          json={'reauthentication_token': token(), 'nonce': 'raw'})
    assert done.status_code == 202, done.text


def test_social_sign_in_does_not_take_over_a_password_account(client, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr('app.social.signing_key', lambda provider, token: key.public_key())
    _register(client)
    token = jwt.encode({
        'iss': 'https://appleid.apple.com', 'aud': 'com.hexio.astroshuklaji', 'sub': 'apple-2',
        'email': 'seeker@example.com', 'email_verified': True, 'exp': int(time.time()) + 600,
    }, key, algorithm='RS256')
    response = client.post('/api/v1/auth/social/apple', headers=HEADERS, json={'id_token': token})
    assert response.status_code == 409
    assert response.json()['code'] == 'identity_link_required'
