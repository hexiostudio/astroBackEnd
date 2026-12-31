from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .db import Base, SessionLocal, engine
from .errors import ApiError, api_error_handler
from .routers import account, astro, auth, catalog, chat, kundali, me, places, purchases, recovery
from .seed import seed_guides


def ensure_ready() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_guides(db)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_ready()
    yield


app = FastAPI(title='AstroShuklaJi Chat API', version='1.0.0', lifespan=lifespan)
app.add_exception_handler(ApiError, api_error_handler)

origins = [item.strip() for item in settings().cors_origins.split(',') if item.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins or ['*'],
    allow_credentials=False,
    allow_methods=['*'],
    allow_headers=['*'],
)

app.include_router(auth.router)
app.include_router(places.router)
app.include_router(me.router)
app.include_router(catalog.router)
app.include_router(chat.router)
app.include_router(kundali.router)
app.include_router(account.router)
app.include_router(astro.router)
app.include_router(purchases.router)
app.include_router(recovery.router)


@app.get('/')
def root():
    return {'service': 'AstroShuklaJi Chat API', 'api': '/api/v1', 'docs': '/docs'}


@app.get('/api/v1')
def api_root():
    return {'service': 'AstroShuklaJi Chat API', 'product': settings().product_id}
