"""Idempotently create the schema and apply every migration, in order."""

import logging
from pathlib import Path

from sqlalchemy.engine import Engine

LOGGER = logging.getLogger(__name__)


def split_statements(sql: str) -> list[str]:
    """Split a script on semicolons; the project's SQL has none inside literals."""
    return [statement.strip() for statement in sql.split(";") if statement.strip()]


def apply_schema(engine: Engine, database_dir: Path) -> list[str]:
    """Run schema.sql, then each migration, on one connection.

    schema.sql uses IF NOT EXISTS and the migrations guard themselves through
    information_schema checks, so reruns on an existing database are safe. A
    single connection is required because the migrations use session variables.
    """
    scripts = [database_dir / "schema.sql"]
    scripts += sorted((database_dir / "migrations").glob("*.sql"))

    with engine.begin() as connection:
        for script in scripts:
            for statement in split_statements(script.read_text(encoding="utf-8")):
                connection.exec_driver_sql(statement)
            LOGGER.info("Applied %s", script.name)
    return [script.name for script in scripts]
