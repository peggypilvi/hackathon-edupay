from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session

from .config import database_url


class Base(DeclarativeBase):
    pass


@lru_cache(maxsize=1)
def engine():
    return create_engine(database_url(), pool_pre_ping=True)


def database_session():
    with Session(engine()) as session:
        yield session
