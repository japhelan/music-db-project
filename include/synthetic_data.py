"""Seeded synthetic users, library instances and listening instances.

Albums, genres and media come from the ETL-loaded MusicBrainz data; only the
User, Library_Instance, Listening_Instance and Rating tables are generated. All
generated users use SYNTHETIC_EMAIL_DOMAIN so reruns can replace them without
touching real users.

    python -m include.synthetic_data --users 200 --seed 42
"""

import argparse
import logging
import math
import os
import random
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from itertools import accumulate
from typing import Any, Iterator, Sequence

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

LOGGER = logging.getLogger(__name__)

SYNTHETIC_EMAIL_DOMAIN = "synthetic.example"
BATCH_SIZE = 5000

FIRST_NAMES = (
    "Ava",
    "Liam",
    "Noah",
    "Emma",
    "Olivia",
    "Ethan",
    "Mia",
    "Lucas",
    "Zoe",
    "Mason",
    "Ivy",
    "Leo",
    "Nora",
    "Owen",
    "Ruby",
    "Eli",
    "Maya",
    "Jack",
    "Chloe",
    "Sam",
    "Priya",
    "Diego",
    "Aiko",
    "Omar",
    "Sofia",
    "Kofi",
)
LAST_NAMES = (
    "Smith",
    "Garcia",
    "Chen",
    "Patel",
    "Nguyen",
    "Kim",
    "Silva",
    "Brown",
    "Khan",
    "Rossi",
    "Muller",
    "Okafor",
    "Tanaka",
    "Cohen",
    "Lopez",
    "Ivanov",
    "Dubois",
    "Haddad",
    "Larsen",
    "Murphy",
)

# Relative popularity of each medium for a modern listener.
BASE_MEDIUM_WEIGHTS = {
    "Digital Media": 55,
    "CD": 15,
    "Vinyl": 12,
    '12" Vinyl': 4,
    '7" Vinyl': 3,
    "Cassette": 3,
    "SACD": 1,
    "DVD": 1,
    "Blu-ray": 1,
    "Other": 2,
}
# Albums released before this year skew toward physical media.
OLD_RELEASE_YEAR = 2000
OLD_RELEASE_BOOST = {"CD": 3, "Vinyl": 4, '12" Vinyl': 3, '7" Vinyl': 3, "Cassette": 3}

# Hour-of-day weights: quiet overnight, peaking in the evening.
HOUR_WEIGHTS = (
    1,
    1,
    1,
    1,
    1,
    2,
    3,
    5,
    5,
    4,
    4,
    5,
    6,
    5,
    5,
    5,
    6,
    8,
    10,
    12,
    12,
    10,
    6,
    3,
)

ZIPF_EXPONENT = 1.0
FAVORITE_GENRE_SHARE = 0.7
LIBRARY_LISTEN_SHARE = 0.8
FAVORITE_RATE = 0.12
DEFAULT_RATING_RATE = 0.4
RATING_MEAN = 3.7
RATING_USER_BIAS_SIGMA = 0.5
RATING_NOISE_SIGMA = 0.9
MAX_RATING_DELAY_DAYS = 30
LIBRARY_SIGMA = 0.6
LISTENS_SIGMA = 1.0
WEEKDAY_ACCEPT_RATE = 0.6


@dataclass(frozen=True)
class AlbumInfo:
    id: int
    release_date: date | None
    genre_ids: tuple[int, ...] = ()


@dataclass
class SyntheticData:
    users: list[tuple[str, str]]
    library: list[tuple[int, int, date, bool]]
    listening: list[tuple[int, int, datetime, int | None, bool, datetime]]


class WeightedPool:
    """Weighted sampling with replacement over a fixed list of albums."""

    def __init__(self, items: Sequence[AlbumInfo], weights: Sequence[float]):
        self.items = list(items)
        self.cum_weights = list(accumulate(weights))

    def __len__(self) -> int:
        return len(self.items)

    def pick(self, rng: random.Random) -> AlbumInfo:
        return rng.choices(self.items, cum_weights=self.cum_weights)[0]


def zipf_weights(count: int) -> list[float]:
    return [1 / (rank + 1) ** ZIPF_EXPONENT for rank in range(count)]


def lognormal_count(rng: random.Random, mean: float, sigma: float, cap: int) -> int:
    """Heavy-tailed count whose expected value is `mean`."""
    mu = math.log(max(mean, 1)) - sigma**2 / 2
    return max(1, min(cap, round(rng.lognormvariate(mu, sigma))))


def generate_users(rng: random.Random, count: int) -> list[tuple[str, str]]:
    users = []
    for index in range(count):
        first = rng.choice(FIRST_NAMES)
        last = rng.choice(LAST_NAMES)
        email = f"{first}.{last}.{index + 1}@{SYNTHETIC_EMAIL_DOMAIN}".lower()
        users.append((f"{first} {last}", email))
    return users


def build_popularity_pools(
    rng: random.Random, albums: Sequence[AlbumInfo]
) -> tuple[WeightedPool, dict[int, WeightedPool]]:
    """Zipf popularity over a random album ranking, plus one pool per genre."""
    ranked = list(albums)
    rng.shuffle(ranked)
    weights = zipf_weights(len(ranked))
    global_pool = WeightedPool(ranked, weights)

    by_genre: dict[int, tuple[list[AlbumInfo], list[float]]] = {}
    for album, weight in zip(ranked, weights):
        for genre_id in album.genre_ids:
            items, genre_weights = by_genre.setdefault(genre_id, ([], []))
            items.append(album)
            genre_weights.append(weight)
    genre_pools = {
        genre_id: WeightedPool(items, genre_weights)
        for genre_id, (items, genre_weights) in by_genre.items()
    }
    return global_pool, genre_pools


def sample_library(
    rng: random.Random,
    size: int,
    global_pool: WeightedPool,
    genre_pools: dict[int, WeightedPool],
    favorite_genres: Sequence[int],
) -> list[AlbumInfo]:
    """Sample distinct albums, mostly from the user's favorite genres."""
    chosen: dict[int, AlbumInfo] = {}
    for _ in range(size * 20):
        if len(chosen) >= size:
            break
        if favorite_genres and rng.random() < FAVORITE_GENRE_SHARE:
            pool = genre_pools[rng.choice(favorite_genres)]
        else:
            pool = global_pool
        album = pool.pick(rng)
        chosen.setdefault(album.id, album)
    return list(chosen.values())


def random_day(rng: random.Random, start: date, end: date) -> date:
    """Random day in [start, end], biased toward weekends."""
    span = (end - start).days
    day = start + timedelta(days=rng.randint(0, span))
    for _ in range(3):
        if day.weekday() >= 5 or rng.random() < WEEKDAY_ACCEPT_RATE:
            break
        day = start + timedelta(days=rng.randint(0, span))
    return day


def random_timestamp(rng: random.Random, start: date, end: date) -> datetime:
    day = random_day(rng, start, end)
    hour = rng.choices(range(24), weights=HOUR_WEIGHTS)[0]
    return datetime.combine(day, time(hour, rng.randint(0, 59), rng.randint(0, 59)))


def pick_medium(
    rng: random.Random,
    medium_ids: dict[str, int],
    preferred: str,
    release_date: date | None,
) -> int | None:
    if not medium_ids:
        return None
    if rng.random() < 0.6 and preferred in medium_ids:
        return medium_ids[preferred]
    names = list(medium_ids)
    is_old = release_date is not None and release_date.year < OLD_RELEASE_YEAR
    weights = [
        BASE_MEDIUM_WEIGHTS.get(name, 1)
        * (OLD_RELEASE_BOOST.get(name, 1) if is_old else 1)
        for name in names
    ]
    return medium_ids[rng.choices(names, weights=weights)[0]]


def first_listen_flags(
    listens: list[tuple[int, datetime, int | None]],
) -> list[tuple[int, datetime, int | None, bool, datetime]]:
    """Sort listens and derive first_listen/first_listened_at per album."""
    first_seen: dict[int, datetime] = {}
    ordered = sorted(listens, key=lambda row: row[1])
    for album_id, listened_at, _ in ordered:
        first_seen.setdefault(album_id, listened_at)
    flagged = []
    emitted: set[int] = set()
    for album_id, listened_at, medium_id in ordered:
        is_first = album_id not in emitted
        emitted.add(album_id)
        flagged.append(
            (album_id, listened_at, medium_id, is_first, first_seen[album_id])
        )
    return flagged


def generate_activity(
    rng: random.Random,
    user_ids: Sequence[int],
    albums: Sequence[AlbumInfo],
    medium_ids: dict[str, int],
    *,
    avg_library: float,
    avg_listens: float,
    today: date,
    history_days: int,
) -> tuple[list[tuple], list[tuple]]:
    """Return (library_rows, listening_rows) for the given user ids.

    Guarantees: library rows are unique per (user, album); every listen is on
    or after the album's release date, and listens of library albums are on or
    after date_added.
    """
    history_start = today - timedelta(days=history_days)
    albums = [a for a in albums if a.release_date is None or a.release_date <= today]
    if not albums or not user_ids:
        return [], []

    global_pool, genre_pools = build_popularity_pools(rng, albums)
    genre_ids = list(genre_pools)
    medium_names = list(medium_ids)

    def earliest(album: AlbumInfo) -> date:
        release = album.release_date
        return max(release, history_start) if release else history_start

    library_rows: list[tuple] = []
    listening_rows: list[tuple] = []

    for user_id in user_ids:
        favorite_genres = (
            rng.sample(genre_ids, min(len(genre_ids), rng.randint(1, 3)))
            if genre_ids
            else []
        )
        preferred_medium = rng.choice(medium_names) if medium_names else ""

        size = lognormal_count(rng, avg_library, LIBRARY_SIGMA, len(albums))
        library = sample_library(rng, size, global_pool, genre_pools, favorite_genres)

        added: dict[int, date] = {}
        for album in library:
            date_added = random_day(rng, earliest(album), today)
            added[album.id] = date_added
            library_rows.append(
                (user_id, album.id, date_added, rng.random() < FAVORITE_RATE)
            )

        # Repeat listens concentrate on a few library albums.
        rng.shuffle(library)
        library_pool = WeightedPool(library, zipf_weights(len(library)))

        listens: list[tuple[int, datetime, int | None]] = []
        for _ in range(lognormal_count(rng, avg_listens, LISTENS_SIGMA, 10**7)):
            if rng.random() < LIBRARY_LISTEN_SHARE:
                album = library_pool.pick(rng)
                start = added[album.id]
            else:
                album = global_pool.pick(rng)
                start = added.get(album.id) or earliest(album)
            listened_at = random_timestamp(rng, start, today)
            medium_id = pick_medium(
                rng, medium_ids, preferred_medium, album.release_date
            )
            listens.append((album.id, listened_at, medium_id))

        for album_id, listened_at, medium_id, is_first, first_at in first_listen_flags(
            listens
        ):
            listening_rows.append(
                (user_id, album_id, listened_at, medium_id, is_first, first_at)
            )

    return library_rows, listening_rows


def generate_ratings(
    rng: random.Random,
    listening_rows: Sequence[tuple],
    *,
    rating_rate: float,
    today: date,
) -> list[tuple[int, int, int, date]]:
    """Rate a share of each user's listened albums, as (user, album, score, date).

    Scores are 1-5, skewed upward, with a per-user bias so some users rate
    harshly and others generously. date_rated is on or after the first listen.
    """
    bias: dict[int, float] = {}
    rows = []
    for user_id, album_id, _, _, is_first, first_listened_at in listening_rows:
        if not is_first:
            continue
        if user_id not in bias:
            bias[user_id] = rng.gauss(0, RATING_USER_BIAS_SIGMA)
        if rng.random() >= rating_rate:
            continue
        score = round(rng.gauss(RATING_MEAN + bias[user_id], RATING_NOISE_SIGMA))
        first_day = first_listened_at.date()
        date_rated = min(
            today, first_day + timedelta(days=rng.randint(0, MAX_RATING_DELAY_DAYS))
        )
        rows.append((user_id, album_id, max(1, min(5, score)), date_rated))
    return rows


def get_engine() -> Engine:
    url = "mysql+pymysql://{user}:{password}@{host}:{port}/{database}".format(
        user=os.getenv("MYSQL_USER", "root"),
        password=os.getenv(
            "MYSQL_ROOT_PASSWORD", os.getenv("MYSQL_PASSWORD", "example")
        ),
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=os.getenv("MYSQL_PORT", "3307"),
        database=os.getenv("MYSQL_DATABASE", "music"),
    )
    return create_engine(url)


def load_album_info(connection) -> list[AlbumInfo]:
    genres: dict[int, list[int]] = {}
    for album_id, genre_id in connection.execute(
        text("SELECT album_id, genre_id FROM Genre_Album")
    ):
        genres.setdefault(album_id, []).append(genre_id)
    return [
        AlbumInfo(album_id, release_date, tuple(genres.get(album_id, ())))
        for album_id, release_date in connection.execute(
            text("SELECT id, first_release_date FROM Album")
        )
    ]


def delete_synthetic_data(connection) -> None:
    like = {"pattern": f"%@{SYNTHETIC_EMAIL_DOMAIN}"}
    for table in ("Listening_Instance", "Library_Instance", "Rating"):
        connection.execute(
            text(
                f"DELETE t FROM {table} t JOIN `User` u ON u.id = t.user_id "
                "WHERE u.email LIKE :pattern AND u.password_hash IS NULL"
            ),
            like,
        )
    connection.execute(
        text("DELETE FROM `User` WHERE email LIKE :pattern AND password_hash IS NULL"), like
    )


def chunks(rows: list[Any], size: int = BATCH_SIZE) -> Iterator[list[Any]]:
    for start in range(0, len(rows), size):
        yield rows[start : start + size]


def populate(
    engine: Engine,
    *,
    users: int = 100,
    avg_library: float = 40,
    avg_listens: float = 200,
    history_days: int = 730,
    rating_rate: float = DEFAULT_RATING_RATE,
    seed: int | None = None,
    today: date | None = None,
) -> dict[str, int]:
    """Replace all synthetic data with a freshly generated set."""
    rng = random.Random(seed)
    today = today or date.today()

    with engine.begin() as connection:
        albums = load_album_info(connection)
        if not albums:
            raise RuntimeError("Album table is empty; run the ETL before generating")
        medium_ids = {
            name: medium_id
            for medium_id, name in connection.execute(
                text("SELECT id, name FROM Medium")
            )
        }
        delete_synthetic_data(connection)

        user_rows = generate_users(rng, users)
        for batch in chunks(user_rows):
            connection.execute(
                text("INSERT INTO `User` (name, email) VALUES (:name, :email)"),
                [{"name": name, "email": email} for name, email in batch],
            )
        email_to_id = {
            email: user_id
            for user_id, email in connection.execute(
                text(
                    "SELECT id, email FROM `User` "
                    "WHERE email LIKE :pattern AND password_hash IS NULL"
                ),
                {"pattern": f"%@{SYNTHETIC_EMAIL_DOMAIN}"},
            )
        }
        user_ids = [email_to_id[email] for _, email in user_rows]

        library_rows, listening_rows = generate_activity(
            rng,
            user_ids,
            albums,
            medium_ids,
            avg_library=avg_library,
            avg_listens=avg_listens,
            today=today,
            history_days=history_days,
        )

        rating_rows = generate_ratings(
            rng, listening_rows, rating_rate=rating_rate, today=today
        )

        for batch in chunks(library_rows):
            connection.execute(
                text(
                    "INSERT INTO Library_Instance "
                    "(user_id, album_id, date_added, is_favorite) "
                    "VALUES (:user_id, :album_id, :date_added, :is_favorite)"
                ),
                [
                    dict(zip(("user_id", "album_id", "date_added", "is_favorite"), row))
                    for row in batch
                ],
            )
        columns = (
            "user_id",
            "album_id",
            "listened_at",
            "medium_id",
            "first_listen",
            "first_listened_at",
        )
        for batch in chunks(listening_rows):
            connection.execute(
                text(
                    "INSERT INTO Listening_Instance "
                    f"({', '.join(columns)}) "
                    f"VALUES ({', '.join(':' + c for c in columns)})"
                ),
                [dict(zip(columns, row)) for row in batch],
            )
        for batch in chunks(rating_rows):
            connection.execute(
                text(
                    "INSERT INTO Rating (user_id, album_id, score, date_rated) "
                    "VALUES (:user_id, :album_id, :score, :date_rated)"
                ),
                [
                    dict(zip(("user_id", "album_id", "score", "date_rated"), row))
                    for row in batch
                ],
            )

    summary = {
        "users": len(user_rows),
        "library_instances": len(library_rows),
        "listening_instances": len(listening_rows),
        "ratings": len(rating_rows),
    }
    LOGGER.info("Generated synthetic data: %s", summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--users", type=int, default=100)
    parser.add_argument("--avg-library", type=float, default=40)
    parser.add_argument("--avg-listens", type=float, default=200)
    parser.add_argument("--history-days", type=int, default=730)
    parser.add_argument(
        "--rating-rate",
        type=float,
        default=DEFAULT_RATING_RATE,
        help="share of listened albums that get a rating (0-1)",
    )
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)
    engine = get_engine()
    try:
        print(
            populate(
                engine,
                users=args.users,
                avg_library=args.avg_library,
                avg_listens=args.avg_listens,
                history_days=args.history_days,
                rating_rate=args.rating_rate,
                seed=args.seed,
            )
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
