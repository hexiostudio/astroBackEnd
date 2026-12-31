# BackendForChatAstroApp

FastAPI backend for the AstroShuklaJi chat app. It speaks the same `/api/v1` contract the Expo app already uses.

Chat replies come from the OpenAI ChatGPT API. Birth charts, sun signs, numerology, panchang, and daily horoscopes live in `app/astro/`.

## Run

```powershell
cd D:\Projects\astropandint\BackendForChatAstroApp
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
# set OPENAI_API_KEY and JWT_SECRET in .env
.\.venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8010
```

- Local: `http://127.0.0.1:8010/api/v1`
- Phone on Wi-Fi: `http://<this-pc-lan-ip>:8010/api/v1`
- Docs: `http://127.0.0.1:8010/docs`

Point the app at it in `AstroSuklaJi/.env`:

```
EXPO_PUBLIC_API_URL=https://astro.photoaistudios.com/api/v1
```

Restart Expo after changing that file.

## ChatGPT

Set `OPENAI_API_KEY` in `.env`. Empty key makes `POST .../messages` return `503 generation_unavailable`.

If OpenAI rejects a call, the app gets `503 generation_failed` and the server's `stderr.log` shows OpenAI's error code. Unanswered messages do not count toward the monthly limit (`MONTHLY_MESSAGE_LIMIT`, default 500).

## Purchases

- `POST /products/{product}/purchases/verify` and `/purchases/restore` check Apple's signature on `signed_transaction`. No App Store key is needed. Only the signed data is trusted; other fields are ignored. Google Play purchases are not supported yet.
- In App Store Connect, set the App Store Server Notifications (Version 2) URL, for Production and Sandbox, to `https://astro.photoaistudios.com/api/v1/apple/notifications`. Without it, refunds and turned-off auto-renew are not seen.

## Sign-in and password reset

- `POST /auth/social/apple` and `/auth/social/google` take `identity_token`, and optionally `nonce`, `display_name` and `date_of_birth`. They reply like login. Google also needs `GOOGLE_CLIENT_IDS` (comma-separated) in `.env`.
- `POST /auth/password-reset/request` takes `email` and mails a 6-digit code. `POST /auth/password-reset/confirm` takes `email`, `code` and `new_password`.
- Mail goes through the server's sendmail from `MAIL_FROM`. To use a mailbox instead, set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME` and `SMTP_PASSWORD`.
- `DELETE /me` deletes the account and its data and returns 204.

## Tests

```powershell
.\.venv\Scripts\python -m pytest -q
```

## Deploy on cPanel

This API is FastAPI (ASGI). cPanel **Setup Python App** runs Passenger (WSGI), so `passenger_wsgi.py` wraps the app with `a2wsgi`.

1. In cPanel, create a subdomain such as `api.yourdomain.com`.
2. Open **Software → Setup Python App → Create Application**:
   - Python: **3.11** or **3.12**
   - Application root: `astro-api` (outside `public_html`)
   - Application URL: the subdomain
   - Startup file: `passenger_wsgi.py`
   - Entry point: `application`
3. Upload the project files into `/home/USER/astro-api` (`app/`, `passenger_wsgi.py`, `requirements-cpanel.txt`, `.env`). Do not upload `.venv`. Overwrite the CloudLinux starter `passenger_wsgi.py`.
4. Put production values in `.env`. Change `JWT_SECRET`. Keep `DATABASE_URL=sqlite:///./data/astrochat.db`. Set `CORS_ORIGINS=*`.
5. On the Python app page, add `requirements-cpanel.txt`, click **Run Pip Install**, then **Restart**.
6. Open `https://api.yourdomain.com/api/v1`. Then point the Expo app at that URL.

If the app fails to start, read `stderr.log` in the application root, or run `python -c "from passenger_wsgi import application"` inside the virtualenv. Replace the generated CloudLinux `passenger_wsgi.py`; leaving that starter file in place can raise `RecursionError`.
