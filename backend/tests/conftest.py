import os
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from papercrush.db import Database

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEST_DB_URL = os.environ.get(
    "PAPERCRUSH_TEST_DATABASE_URL",
    "postgresql+psycopg://papercrush:papercrush@localhost:5433/papercrush_test",
)


def alembic_config(url: str) -> Config:
    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "migrations"))
    cfg.attributes["database_url"] = url
    cfg.attributes["configure_logger"] = False
    return cfg


def reset_schema(url: str) -> None:
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    engine.dispose()


@pytest.fixture(scope="session")
def migrated_db_url() -> str:
    try:
        engine = create_engine(TEST_DB_URL)
        with engine.connect():
            pass
        engine.dispose()
    except OperationalError:
        pytest.skip(
            "PostgreSQL test database unavailable; run `docker compose up -d db` "
            "or set PAPERCRUSH_TEST_DATABASE_URL"
        )
    reset_schema(TEST_DB_URL)
    command.upgrade(alembic_config(TEST_DB_URL), "head")
    return TEST_DB_URL


@pytest.fixture
def database(migrated_db_url: str) -> Iterator[Database]:
    db = Database(migrated_db_url)
    with db.engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE openalex_cache, deck_logs, search_logs, paper_profiles,"
                " paper_embeddings, papers CASCADE"
            )
        )
    yield db
    db.dispose()
