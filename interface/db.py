import os

import pymysql


def get_connection():
    return pymysql.connect(
        host=os.getenv("MYSQL_HOST", "mysql"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_USER", "root"),
        password=os.getenv(
            "MYSQL_ROOT_PASSWORD",
            os.getenv("MYSQL_PASSWORD", "example"),
        ),
        database=os.getenv("MYSQL_DATABASE", "music"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
    )


def fetch_all(sql, params=None):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(sql, params or ())
            return cursor.fetchall()


def execute_write(sql, params=None):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(sql, params or ())
            row_count = cursor.rowcount
        connection.commit()
        return row_count


def execute_insert(sql, params=None):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(sql, params or ())
            inserted_id = cursor.lastrowid
        connection.commit()
        return inserted_id
