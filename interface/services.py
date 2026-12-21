import re

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from interface.db import get_connection
from interface.queries import (
    EXISTING_FIRST_LISTEN,
    INSERT_LISTENING_INSTANCE,
    MOVE_FIRST_LISTEN,
    UPSERT_RATING,
)

PASSWORD_HASHER = PasswordHasher()
# Verify a hash even for unknown accounts.
DUMMY_PASSWORD_HASH = PASSWORD_HASHER.hash("not-a-real-account-password")


def register_user(name, email, password):
    name = name.strip()
    email = email.strip()
    if not name or len(name) > 50:
        raise ValueError("Name must contain 1 to 50 characters.")
    if len(email) > 100 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("Enter a valid email address.")
    if email.rsplit("@", 1)[1].lower() == "synthetic.example":
        raise ValueError("This email domain is reserved for synthetic users.")
    if not 12 <= len(password) <= 1024:
        raise ValueError("Password must contain 12 to 1024 characters.")
    password_hash = PASSWORD_HASHER.hash(password)
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO `User` (name, email, password_hash) VALUES (%s, %s, %s)",
                (name, email, password_hash),
            )
        connection.commit()


def authenticate(email, password):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id, name, password_hash FROM `User` WHERE email = %s",
                (email.strip(),),
            )
            user = cursor.fetchone()
    password_hash = user["password_hash"] if user and user["password_hash"] else None
    try:
        PASSWORD_HASHER.verify(password_hash or DUMMY_PASSWORD_HASH, password)
    except VerifyMismatchError:
        return None
    if not password_hash:
        return None
    return {"id": user["id"], "name": user["name"]}


def record_listening(user_id, album_id, listened_at, medium_id, first_listen, rating):
    with get_connection() as connection:
        try:
            with connection.cursor() as cursor:
                # Serialize first-listen changes for this user, including the first insert.
                cursor.execute("SELECT id FROM `User` WHERE id = %s FOR UPDATE", (user_id,))
                if cursor.fetchone() is None:
                    raise ValueError("User no longer exists.")
                first_listened_at = listened_at if first_listen else None
                if not first_listen:
                    cursor.execute(EXISTING_FIRST_LISTEN, (user_id, album_id))
                    existing = cursor.fetchone()
                    if existing:
                        first_listened_at = existing["first_listened_at"]
                cursor.execute(
                    INSERT_LISTENING_INSTANCE,
                    (user_id, album_id, listened_at, medium_id, first_listen, first_listened_at),
                )
                if first_listen:
                    cursor.execute(
                        MOVE_FIRST_LISTEN,
                        (listened_at, user_id, album_id, cursor.lastrowid),
                    )
                if rating is not None:
                    cursor.execute(UPSERT_RATING, (rating, user_id, album_id, listened_at.date()))
            connection.commit()
        except Exception:
            connection.rollback()
            raise
