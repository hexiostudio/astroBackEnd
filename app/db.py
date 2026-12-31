from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import ROOT, settings


class Base(DeclarativeBase):
    pass


def _engine():
    url = settings().database_url
    if url.startswith('sqlite:///'):
        raw = url.removeprefix('sqlite:///')
        path = Path(raw)
        if not path.is_absolute():
            path = ROOT / path
        path.parent.mkdir(parents=True, exist_ok=True)
        url = f'sqlite:///{path.as_posix()}'
        return create_engine(url, connect_args={'check_same_thread': False})
    return create_engine(url)


engine = _engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
