from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from .config import database_url


def make_engine(url: str):
    if url.startswith("sqlite"):
        engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 15})

        @event.listens_for(engine, "connect")
        def _pragmas(conn, _record):
            conn.isolation_level = None  # we send BEGIN ourselves, below
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA journal_mode=WAL")

        @event.listens_for(engine, "begin")
        def _begin(conn):
            # Take the write lock up front. A plain BEGIN that reads and then writes fails at
            # once with "database is locked" when another request wrote in between.
            conn.exec_driver_sql("BEGIN IMMEDIATE")

        return engine
    # Small pool: many serverless instances share one Neon database.
    # prepare_threshold=None keeps psycopg compatible with Neon's transaction pooler.
    return create_engine(
        url,
        pool_size=3,
        max_overflow=5,
        pool_pre_ping=True,
        pool_recycle=240,
        connect_args={"prepare_threshold": None},
    )


engine = make_engine(database_url())
SessionLocal = sessionmaker(engine, expire_on_commit=False)


@contextmanager
def transaction() -> Iterator[Session]:
    """Commit on success, roll back on any exception."""
    with SessionLocal() as session, session.begin():
        yield session
