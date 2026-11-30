import asyncio
import logging
from pathlib import Path
from typing import Optional

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import create_async_engine
from alembic import command
from alembic.config import Config

from app.config import settings
from app.database import Base
import app.models  # noqa: F401

logger = logging.getLogger("nova.migrate")

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _build_alembic_config(db_url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def _sync_legacy_columns(sync_conn: sa.Connection) -> None:
    inspector = sa.inspect(sync_conn)
    tables = set(inspector.get_table_names())

    if "alerts" in tables:
        alert_cols = {col["name"] for col in inspector.get_columns("alerts")}
        if "is_resolved" not in alert_cols:
            sync_conn.execute(sa.text("ALTER TABLE alerts ADD COLUMN is_resolved BOOLEAN DEFAULT FALSE"))

    if "devices" in tables:
        dev_cols = {col["name"] for col in inspector.get_columns("devices")}
        if "is_snoozed" not in dev_cols:
            sync_conn.execute(sa.text("ALTER TABLE devices ADD COLUMN is_snoozed BOOLEAN DEFAULT FALSE"))
        if "snooze_until" not in dev_cols:
            col_type = "TIMESTAMP WITH TIME ZONE" if sync_conn.dialect.name == "postgresql" else "DATETIME"
            sync_conn.execute(sa.text(f"ALTER TABLE devices ADD COLUMN snooze_until {col_type}"))
        if "snooze_reason" not in dev_cols:
            sync_conn.execute(sa.text("ALTER TABLE devices ADD COLUMN snooze_reason VARCHAR"))


async def inspect_migration_state(db_url: str) -> tuple[bool, bool]:
    temp_engine = create_async_engine(db_url)
    try:
        async with temp_engine.begin() as conn:
            def _check(sync_conn: sa.Connection) -> tuple[bool, bool]:
                inspector = sa.inspect(sync_conn)
                tables = set(inspector.get_table_names())
                has_legacy_schema = "users" in tables and "alembic_version" not in tables
                if has_legacy_schema:
                    Base.metadata.create_all(sync_conn)
                    _sync_legacy_columns(sync_conn)
                return has_legacy_schema, "alembic_version" in tables

            return await conn.run_sync(_check)
    finally:
        await temp_engine.dispose()


def run_migrations(database_url: Optional[str] = None) -> str:
    target_url = database_url or settings.DATABASE_URL
    alembic_cfg = _build_alembic_config(target_url)

    has_legacy_schema, _ = asyncio.run(inspect_migration_state(target_url))
    if has_legacy_schema:
        # Stamp pre-Alembic databases created via Base.metadata.create_all so existing data is preserved.
        logger.info("Detected legacy pre-Alembic schema; stamping revision head.")
        command.stamp(alembic_cfg, "head")
        return "stamped"

    logger.info("Running Alembic upgrade head.")
    command.upgrade(alembic_cfg, "head")
    return "upgraded"


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_migrations()
