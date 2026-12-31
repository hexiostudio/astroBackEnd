import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ['DATABASE_URL'] = f'sqlite:///{(ROOT / "data" / "test.db").as_posix()}'
os.environ['JWT_SECRET'] = 'test-secret'
os.environ['OPENAI_API_KEY'] = 'test-key'
os.environ['KUNDALI_MODE'] = 'local'

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.db import Base, engine
from app.main import app

settings.cache_clear()


@pytest.fixture()
def client(monkeypatch):
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    from app.db import SessionLocal
    from app.seed import seed_guides

    db = SessionLocal()
    try:
        seed_guides(db)
    finally:
        db.close()

    monkeypatch.setattr('app.routers.chat.complete', lambda messages: 'Namaste. The chart speaks in themes, not verdicts.')
    with TestClient(app) as test_client:
        yield test_client


HEADERS = {'X-Client-App': 'astroshuklaji-android'}
