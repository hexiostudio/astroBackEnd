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
