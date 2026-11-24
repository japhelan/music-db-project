import random
from datetime import date, datetime

import pytest

from include.synthetic_data import (
    AlbumInfo,
    first_listen_flags,
    generate_activity,
    generate_ratings,
    generate_users,
)

TODAY = date(2026, 1, 1)
MEDIA = {"CD": 1, "Digital Media": 2, "Vinyl": 3}


@pytest.fixture
def albums():
    return [
        AlbumInfo(
            id=i,
            release_date=date(1990 + i % 35, 1, 1) if i % 7 else None,
            genre_ids=(i % 5 + 1,),
        )
        for i in range(1, 301)
    ]


def run(albums, seed=7, **overrides):
    params = dict(avg_library=15, avg_listens=60, today=TODAY, history_days=365)
    params.update(overrides)
    return generate_activity(random.Random(seed), [1, 2, 3, 4], albums, MEDIA, **params)


def test_same_seed_is_reproducible(albums):
    assert run(albums) == run(albums)
    assert run(albums, seed=1) != run(albums, seed=2)


def test_generated_users_have_unique_emails():
    users = generate_users(random.Random(0), 500)
    assert len({email for _, email in users}) == 500


def test_library_rows_are_unique_and_dated_after_release(albums):
    library, _ = run(albums)
    release = {a.id: a.release_date for a in albums}

    keys = [(user_id, album_id) for user_id, album_id, _, _ in library]
    assert len(keys) == len(set(keys))
    for _, album_id, date_added, _ in library:
        assert date_added <= TODAY
        if release[album_id]:
            assert date_added >= release[album_id]


def test_listens_respect_release_and_library_dates(albums):
    library, listening = run(albums)
    release = {a.id: a.release_date for a in albums}
    added = {(u, a): d for u, a, d, _ in library}

    assert listening
    for user_id, album_id, listened_at, medium_id, _, _ in listening:
        assert listened_at.date() <= TODAY
        assert medium_id in MEDIA.values()
        if release[album_id]:
            assert listened_at.date() >= release[album_id]
        if (user_id, album_id) in added:
            assert listened_at.date() >= added[(user_id, album_id)]


def test_first_listen_matches_earliest_listen_per_user_album(albums):
    _, listening = run(albums)

    earliest = {}
    for user_id, album_id, listened_at, *_ in listening:
        key = (user_id, album_id)
        earliest[key] = min(earliest.get(key, listened_at), listened_at)

    firsts = set()
    for user_id, album_id, listened_at, _, is_first, first_at in listening:
        key = (user_id, album_id)
        assert first_at == earliest[key]
        assert is_first == (listened_at == first_at and key not in firsts)
        if is_first:
            firsts.add(key)
    assert firsts == set(earliest)


def test_first_listen_flags_marks_only_one_row_on_timestamp_tie():
    at = datetime(2025, 1, 1)
    flagged = first_listen_flags([(9, at, None), (9, at, None)])
    assert [row[3] for row in flagged] == [True, False]


def test_albums_released_in_future_are_never_used(albums):
    future = AlbumInfo(id=999, release_date=date(2030, 1, 1), genre_ids=(1,))
    library, listening = run(albums + [future])
    assert all(row[1] != 999 for row in library)
    assert all(row[1] != 999 for row in listening)


def test_ratings_follow_listening_history_and_score_rules(albums):
    _, listening = run(albums, avg_listens=120)
    first_listen = {
        (u, a): first_at for u, a, _, _, is_first, first_at in listening if is_first
    }

    ratings = generate_ratings(
        random.Random(5), listening, rating_rate=0.5, today=TODAY
    )

    keys = [(user_id, album_id) for user_id, album_id, _, _ in ratings]
    assert len(keys) == len(set(keys))
    assert 0 < len(ratings) < len(first_listen)
    for user_id, album_id, score, date_rated in ratings:
        assert 1 <= score <= 5
        assert date_rated <= TODAY
        assert date_rated >= first_listen[(user_id, album_id)].date()


def test_rating_rate_extremes(albums):
    _, listening = run(albums)
    listened = {(u, a) for u, a, *_ in listening}

    assert generate_ratings(random.Random(1), listening, rating_rate=0, today=TODAY) == []
    everything = generate_ratings(random.Random(1), listening, rating_rate=1, today=TODAY)
    assert {(u, a) for u, a, _, _ in everything} == listened
