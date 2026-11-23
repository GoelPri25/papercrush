import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from papercrush.models import Base
from tests.conftest import alembic_config

pytestmark = pytest.mark.db


def test_models_match_migrations(migrated_db_url: str) -> None:
    engine = create_engine(migrated_db_url)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    engine.dispose()
    assert diff == [], f"ORM models drifted from migrations: {diff}"


def test_downgrade_and_upgrade_roundtrip(migrated_db_url: str) -> None:
    cfg = alembic_config(migrated_db_url)
    command.downgrade(cfg, "base")
    engine = create_engine(migrated_db_url)
    assert "papers" not in inspect(engine).get_table_names()
    command.upgrade(cfg, "head")
    assert {"papers", "paper_profiles", "search_logs"} <= set(inspect(engine).get_table_names())
    engine.dispose()
