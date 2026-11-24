from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from testcontainers.community.mysql import MySqlContainer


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
