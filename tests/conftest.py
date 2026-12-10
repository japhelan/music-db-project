import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from testcontainers.community.mysql import MySqlContainer

# Airflow versions differ on loading example DAGs by default; keep DagBag to this project's DAGs.
os.environ.setdefault("AIRFLOW__CORE__LOAD_EXAMPLES", "False")


@pytest.fixture(scope="module")
def mysql_engine():
    with MySqlContainer(
        "mysql:8",
        dbname="music",
        dialect="pymysql",
        username="root",
        root_password="test",
        password="test",
    ) as mysql:
        engine = create_engine(mysql.get_connection_url())
        schema = Path("database/schema.sql").read_text(encoding="utf-8")
        with engine.begin() as connection:
            for statement in schema.split(";"):
                if statement.strip():
                    connection.execute(text(statement))
        yield engine
        engine.dispose()
