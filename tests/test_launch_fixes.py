import base64
import hashlib
import re
import time
from datetime import datetime, timedelta, timezone

import httpx
import jwt
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from app import appstore, openai_chat, social
from app.config import settings
from app.db import SessionLocal
from app.errors import ApiError
from app.models import Answer, Kundali, Message, PasswordReset, Purchase, RefreshSession, SocialIdentity, User
from tests.conftest import HEADERS
from tests.test_api import _register

API = '/api/v1/products/astroshuklaji'
DAY = 86_400_000


def _auth(session):
    return {**HEADERS, 'Authorization': f'Bearer {session["access_token"]}'}


def _second_user(client):
    return client.post('/api/v1/auth/register', headers=HEADERS, json={
        'email': 'second@example.com', 'password': 'LongUnique2', 'date_of_birth': '1990-01-01',
    }).json()


@pytest.fixture()
def chat(client):
    auth = _auth(_register(client))
    guide = client.get(f'{API}/companions', headers=auth).json()['results'][0]
    conversation = client.post(f'{API}/conversations', headers=auth, json={'companion_id': guide['id']}).json()
    url = f'{API}/conversations/{conversation["id"]}'

    class Chat:
        headers = auth

        @staticmethod
        def send(text='Namaste', key=None):
            extra = {'Idempotency-Key': key} if key else {}
            return client.post(f'{url}/messages', headers={**auth, **extra}, json={'text': text})

        @staticmethod
        def messages(query=''):
            return client.get(f'{url}/messages{query}', headers=auth).json()

        @staticmethod
        def clear():
            return client.post(f'{url}/clear', headers=auth)

        @staticmethod
        def used():
            return client.get(f'{API}/usage', headers=auth).json()['messages']['used']

    return Chat


def _break_openai(monkeypatch):
    def fail(messages):
        raise ApiError(503, 'generation_failed', 'ChatGPT rejected the request.')
    monkeypatch.setattr('app.routers.chat.complete', fail)


# Chat

def test_openai_rejection_is_a_503_json_error(monkeypatch):
    transport = httpx.MockTransport(lambda request: httpx.Response(401, json={'error': {'code': 'token_invalidated'}}))
    real = httpx.Client
    monkeypatch.setattr(openai_chat.httpx, 'Client', lambda **kw: real(transport=transport, **kw))
    monkeypatch.setattr(settings(), 'openai_api_key', 'x')
    with pytest.raises(ApiError) as caught:
        openai_chat.complete([])
    assert (caught.value.status_code, caught.value.code) == (503, 'generation_failed')


def test_failed_message_is_free_and_a_retry_does_not_repeat_it(chat, monkeypatch):
    with monkeypatch.context() as patch:
        _break_openai(patch)
        failed = chat.send(key='A')
        assert failed.status_code == 503 and failed.json()['code'] == 'generation_failed'
        assert chat.used() == 0
    first = chat.send(key='A').json()
    again = chat.send(key='A').json()
    assert first == again
    assert [m['author'] for m in chat.messages()['results']] == ['assistant', 'user', 'assistant']
    assert chat.used() == 1


def test_retry_of_a_failed_message_does_not_get_a_later_answer(chat, monkeypatch):
    with monkeypatch.context() as patch:
        _break_openai(patch)
        chat.send('first', key='A')
    later = chat.send('second', key='B').json()['assistant_message']['id']
    seen = []
    monkeypatch.setattr('app.routers.chat.complete', lambda messages: seen.extend(messages) or 'answer to first')
    retried = chat.send('first', key='A').json()
    assert retried['assistant_message']['id'] != later
    assert seen[-1] == {'role': 'user', 'content': 'first'}


def test_a_retry_that_overlaps_the_first_request_returns_one_answer(chat, monkeypatch):
    calls = []

    def slow(messages):
        calls.append(1)
        if len(calls) == 1:
            chat.send(key='A')  # the retry arrives and finishes while the first call is still running
        return f'reply {len(calls)}'
    monkeypatch.setattr('app.routers.chat.complete', slow)
    assert chat.send(key='A').status_code == 200
    assert len(chat.messages()['results']) == 3
    assert chat.used() == 1


def test_messages_return_the_newest_page_and_a_cursor(chat):
    for number in range(4):
        chat.send(f'q{number}')
    page = chat.messages('?limit=3')
    assert [m['body'] for m in page['results']][1] == 'q3'
    older = chat.messages(f'?limit=100&cursor={page["next_cursor"]}')
    assert len(older['results']) == 6 and older['next_cursor'] is None
    assert older['results'][-1]['created_at'] < page['results'][0]['created_at']
    assert all(m['created_at'].endswith('Z') for m in page['results'])


def test_limit_blocks_new_messages_but_never_a_crisis(chat, monkeypatch):
    monkeypatch.setattr(settings(), 'monthly_message_limit', 1)
    assert chat.send().status_code == 200
    blocked = chat.send()
    assert (blocked.status_code, blocked.json()['code']) == (429, 'limit_reached')
    assert len(chat.messages()['results']) == 3
    assert chat.send('I want to die').status_code == 200
    chat.clear()
    assert chat.used() == 1


def test_last_months_messages_do_not_count(chat):
    chat.send()
    with SessionLocal() as db:
        db.query(Answer).update({Answer.created_at: datetime.now(timezone.utc) - timedelta(days=32)})
        db.commit()
    assert chat.used() == 0


# Purchases

def _certificate(name, issuer, issuer_key, key, oid=None):
    now = datetime.now(timezone.utc)
    builder = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, name)]))
        .issuer_name(x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, issuer)]))
        .public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=99)).not_valid_after(now + timedelta(days=99))
    )
    if oid:
        builder = builder.add_extension(x509.UnrecognizedExtension(oid, b'\x05\x00'), critical=False)
    return builder.sign(issuer_key, hashes.SHA256())


class FakeApple:
    def __init__(self):
        root, middle, self.key = (ec.generate_private_key(ec.SECP256R1()) for _ in range(3))
        certs = [
            _certificate('leaf', 'middle', middle, self.key, appstore.APPLE_LEAF_OID),
            _certificate('middle', 'root', root, middle, appstore.APPLE_INTERMEDIATE_OID),
            _certificate('root', 'root', root, root),
        ]
        ders = [cert.public_bytes(serialization.Encoding.DER) for cert in certs]
        self.root_hash = hashlib.sha256(ders[2]).hexdigest()
        self.chain = [base64.b64encode(der).decode() for der in ders]

    def sign(self, payload, key=None):
        return jwt.encode(payload, key or self.key, algorithm='ES256', headers={'x5c': self.chain})

    def transaction(self, **changes):
        now = int(time.time() * 1000)
        return self.sign({
            'bundleId': 'com.hexio.astroshuklaji', 'productId': 'com.astro.week', 'transactionId': '1',
            'originalTransactionId': '1', 'purchaseDate': now - 1000, 'expiresDate': now + 7 * DAY,
            'signedDate': now, 'environment': 'Sandbox', **changes,
        })


@pytest.fixture()
def apple(monkeypatch):
    fake = FakeApple()
    monkeypatch.setattr(appstore, 'APPLE_ROOT_SHA256', fake.root_hash)
    return fake


def _verify(client, auth, token):
    return client.post(f'{API}/purchases/verify', headers=auth, json={
        'platform': 'ios', 'product_id': 'com.astro.month', 'transaction_id': 'x', 'original_transaction_id': 'x',
        'purchase_date': 0, 'signed_transaction': token,
    })


def test_verified_purchase_turns_the_subscription_on(client, apple):
    auth = _auth(_register(client))
    bought = _verify(client, auth, apple.transaction())
    assert bought.status_code == 200, bought.text
    body = bought.json()
    assert body['plan_id'] == 'com.astro.week' and body['auto_renew'] is True
    assert re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', body['valid_until'])
    assert client.get(f'{API}/subscription', headers=auth).json() == body


def test_forged_or_foreign_purchases_are_refused(client, apple, monkeypatch):
    auth = _auth(_register(client))
    stranger = ec.generate_private_key(ec.SECP256R1())
    payload = jwt.decode(apple.transaction(), options={'verify_signature': False})
    bad = [
        'junk', '', apple.sign(payload, stranger), FakeApple().transaction(),
        apple.transaction(bundleId='com.other'), apple.transaction(productId='com.other'),
        apple.transaction(expiresDate=None), jwt.encode(payload, 'secret', algorithm='HS256', headers={'x5c': apple.chain}),
        apple.transaction(signedDate=int(time.time() * 1000) - 400 * DAY),
    ]
    for token in bad:
        assert _verify(client, auth, token).status_code == 422, token[:40]
    assert client.post(f'{API}/purchases/verify', headers=auth, json={}).status_code == 422
    assert client.get(f'{API}/subscription', headers=auth).json()['plan_id'] == 'free'


def test_expired_purchase_is_free_and_old_periods_do_not_replace_new_ones(client, apple):
    auth = _auth(_register(client))
    now = int(time.time() * 1000)
    old = apple.transaction(purchaseDate=now - 8 * DAY, expiresDate=now - DAY)
    assert _verify(client, auth, old).json()['plan_id'] == 'free'
    assert _verify(client, auth, apple.transaction(transactionId='2')).json()['plan_id'] == 'com.astro.week'
    assert _verify(client, auth, old).json()['plan_id'] == 'com.astro.week'


def test_one_subscription_serves_one_account(client, apple):
    first, second = _auth(_register(client)), _auth(_second_user(client))
    token = apple.transaction()
    _verify(client, first, token)
    assert _verify(client, second, token).json()['code'] == 'purchase_in_use'
    restored = client.post(f'{API}/purchases/restore', headers=second, json={
        'purchases': [{'signed_transaction': 'junk'}, {'signed_transaction': token}],
    })
    assert restored.json()['plan_id'] == 'com.astro.week'
    assert client.get(f'{API}/subscription', headers=first).json()['plan_id'] == 'free'
    assert client.post(f'{API}/purchases/restore', headers=first, json={}).json()['plan_id'] == 'free'


def test_apple_notifications_update_renewal_and_refund(client, apple):
    auth = _auth(_register(client))
    original = apple.transaction()
    _verify(client, auth, original)
    now = int(time.time() * 1000) + 1000

    def notify(transaction, renew):
        return client.post('/api/v1/apple/notifications', json={'signedPayload': apple.sign({'signedDate': now, 'data': {
            'bundleId': 'com.hexio.astroshuklaji', 'signedTransactionInfo': transaction,
            'signedRenewalInfo': apple.sign({'signedDate': now, 'originalTransactionId': '1', 'autoRenewStatus': renew}),
        }})})
    assert notify(original, 0).status_code == 200
    assert client.get(f'{API}/subscription', headers=auth).json()['auto_renew'] is False
    notify(apple.transaction(revocationDate=now, signedDate=now), 0)
    assert client.get(f'{API}/subscription', headers=auth).json()['plan_id'] == 'free'
    assert _verify(client, auth, original).json()['plan_id'] == 'free'  # signed before the refund
    assert client.post('/api/v1/apple/notifications', json={'signedPayload': 'junk'}).status_code == 422


# Sign-in, password reset, account deletion

@pytest.fixture()
def identity(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(social, 'signing_key', lambda provider, token: key.public_key())

    def make(**changes):
        now = int(time.time())
        return jwt.encode({
            'iss': 'https://appleid.apple.com', 'aud': 'com.hexio.astroshuklaji', 'sub': 'apple-1', 'iat': now,
            'exp': now + 600, 'email': 'seeker@example.com', 'email_verified': 'true', **changes,
        }, key, algorithm='RS256')
    return make


def _apple_login(client, token, **extra):
    return client.post('/api/v1/auth/social/apple', headers=HEADERS, json={'identity_token': token, **extra})


def test_apple_sign_in_creates_then_reuses_the_account(client, identity):
    hashed = hashlib.sha256(b'raw').hexdigest()
    first = _apple_login(client, identity(nonce=hashed), nonce='raw', display_name='Asha')
    assert first.status_code == 200, first.text
    assert first.json()['user']['display_name'] == 'Asha'
    again = _apple_login(client, identity(email=None))
    assert again.json()['user']['id'] == first.json()['user']['id']
    for token, extra in [(identity(aud='other'), {}), (identity(exp=1), {}), (identity(), {'nonce': 'wrong'}), ('junk', {}), ('', {})]:
        assert _apple_login(client, token, **extra).status_code == 422
    underage = _apple_login(client, identity(sub='kid', email='kid@example.com'), date_of_birth='2020-01-01')
    assert underage.json()['code'] == 'underage'


def test_google_needs_a_client_id(client, identity, monkeypatch):
    def login():
        token = identity(iss='https://accounts.google.com', aud='g-client', email_verified=True)
        return client.post('/api/v1/auth/social/google', headers=HEADERS, json={'id_token': token})
    assert login().json()['code'] == 'social_unavailable'
    monkeypatch.setattr(settings(), 'google_client_ids', 'g-client')
    assert login().status_code == 200


@pytest.fixture()
def mailbox(monkeypatch):
    sent = []
    monkeypatch.setattr('app.routers.recovery.mail_ready', lambda: True)
    monkeypatch.setattr('app.routers.recovery.send_mail', lambda to, subject, text: sent.append(text))
    return sent


def _confirm(client, code, password='BrandNew123'):
    return client.post('/api/v1/auth/password-reset/confirm', headers=HEADERS, json={
        'email': 'seeker@example.com', 'code': code, 'new_password': password,
    })


def _request(client, email='seeker@example.com'):
    return client.post('/api/v1/auth/password-reset/request', headers=HEADERS, json={'email': email})


def test_password_reset_and_safe_account_linking(client, identity, mailbox):
    session = _register(client)
    assert _apple_login(client, identity()).json()['code'] == 'email_taken'
    assert _request(client).json() == _request(client, 'nobody@example.com').json() == {'ok': True}
    _request(client)
    assert len(mailbox) == 1  # unknown address and repeat within a minute send nothing
    code = re.search(r'\d{6}', mailbox[0]).group()
    assert _confirm(client, 'nope').status_code == 422
    assert _confirm(client, code).status_code == 200
    assert _confirm(client, code).status_code == 422
    login = client.post('/api/v1/auth/login', headers=HEADERS, json={'email': 'seeker@example.com', 'password': 'BrandNew123'})
    assert login.status_code == 200
    old = client.post('/api/v1/auth/refresh', headers=HEADERS, json={'refresh_token': session['refresh_token']})
    assert old.status_code == 401
    assert _apple_login(client, identity()).json()['user']['id'] == session['user']['id']


def test_reset_code_stops_after_five_wrong_tries(client, mailbox):
    _register(client)
    _request(client)
    for _ in range(5):
        _confirm(client, 'nope')
    assert _confirm(client, re.search(r'\d{6}', mailbox[0]).group()).status_code == 422


def test_delete_me_removes_only_this_account(client, chat, apple, mailbox):
    other = _second_user(client)
    chat.send()
    _verify(client, chat.headers, apple.transaction())
    _request(client)
    assert client.delete('/api/v1/me', headers=chat.headers).status_code == 204
    assert client.get('/api/v1/me', headers=chat.headers).status_code == 401
    with SessionLocal() as db:
        for model in (Message, Answer, Purchase, SocialIdentity, PasswordReset, Kundali):
            assert db.query(model).count() == 0
        assert [user.id for user in db.query(User)] == [other['user']['id']]
        assert db.query(RefreshSession).count() == 1


def test_apple_token_with_a_nonce_needs_the_nonce(client, identity):
    token = identity(nonce=hashlib.sha256(b'raw').hexdigest())
    assert _apple_login(client, token).status_code == 422  # a stolen token sent without its nonce
    assert _apple_login(client, token, nonce=hashlib.sha256(b'raw').hexdigest()).status_code == 422
    assert _apple_login(client, token, nonce='raw').status_code == 200


def test_google_token_nonce_is_checked_only_when_sent(client, identity, monkeypatch):
    monkeypatch.setattr(settings(), 'google_client_ids', 'g-client')
    token = identity(iss='https://accounts.google.com', aud='g-client', email_verified=True, nonce='raw')

    def login(**extra):
        return client.post('/api/v1/auth/social/google', headers=HEADERS, json={'id_token': token, **extra})

    assert login().status_code == 200
    assert login(nonce='wrong').status_code == 422
    assert login(nonce='raw').status_code == 200
