from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from interface import db, services
from interface.queries import (
    ALBUM_DETAIL,
    ALBUM_LIBRARY_COUNT,
    ALBUM_LISTENING_COUNT,
    ALBUM_RELEASES,
    DELETE_LIBRARY_INSTANCE,
    LIBRARY_HISTORY,
    LISTENING_HISTORY,
    OPTION_QUERIES,
    UPSERT_LIBRARY_INSTANCE,
    USER_ALBUM_ACTIVITY,
)
from interface.views.browse import selected_album_id

USER = {"id": 42, "name": "Same Name"}
APP = str(Path("interface/app.py").resolve())
DETAIL_SCRIPT = """
from interface.views.album_detail import render_album_detail
render_album_detail(7, {"id": 42, "name": "Same Name"})
"""


def search_row(album_id, title="Revolver"):
    return {
        "album_id": album_id,
        "title": title,
        "primary_type": "Album",
        "first_release_date": date(1966, 1, 1),
        "first_release_date_precision": "year",
        "release_count": 2,
        "labels": "Capitol, Parlophone",
        "artists": "The Beatles",
        "countries": "United Kingdom",
        "genres": "rock",
        "average_rating": None,
        "listen_count": 3,
    }


class FakeDb:
    def __init__(self):
        self.search_rows = []
        self.results = {
            ALBUM_DETAIL: [
                {
                    "id": 7,
                    "title": "Revolver",
                    "primary_type": "Album",
                    "first_release_date": date(1966, 8, 5),
                    "first_release_date_precision": "day",
                    "musicbrainz_id": "group-7",
                    "artists": "The Beatles",
                    "genres": "psychedelia, rock",
                    "average_rating": 4.5,
                    "rating_count": 2,
                    "listen_count": 5,
                    "library_count": 3,
                }
            ],
            ALBUM_RELEASES: [
                {
                    "id": 1,
                    "title": "Revolver",
                    "release_date": date(1966, 8, 5),
                    "release_date_precision": "day",
                    "country": "United Kingdom",
                    "label": "Parlophone",
                    "musicbrainz_id": "release-uk",
                },
                {
                    "id": 2,
                    "title": "Revolver (US)",
                    "release_date": date(1966, 1, 1),
                    "release_date_precision": None,
                    "country": None,
                    "label": None,
                    "musicbrainz_id": None,
                },
            ],
            USER_ALBUM_ACTIVITY: [
                {"rating": 4, "listen_count": 2, "is_favorite": 1, "in_library": 1}
            ],
            ALBUM_LISTENING_COUNT: [{"listening_count": 6}],
            ALBUM_LIBRARY_COUNT: [{"library_count": 4}],
            LISTENING_HISTORY: [],
            LIBRARY_HISTORY: [],
        }
        self.reads = []
        self.writes = []

    def fetch_all(self, sql, params=None):
        self.reads.append((sql, params))
        if "AS release_count" in sql:
            return self.search_rows
        return self.results.get(sql, [])

    def execute_write(self, sql, params=None):
        self.writes.append((sql, params))
        return 1


@pytest.fixture
def fake_db(monkeypatch):
    fake = FakeDb()
    st.cache_data.clear()
    st.cache_resource.clear()
    monkeypatch.setattr(db, "fetch_all", fake.fetch_all)
    monkeypatch.setattr(db, "execute_write", fake.execute_write)
    yield fake
    st.cache_data.clear()
    st.cache_resource.clear()


def signed_in_app():
    app = AppTest.from_file(APP, default_timeout=10)
    app.session_state["user"] = USER
    return app


def button(app, label):
    return next(b for b in app.button if b.label == label)


def test_selected_album_id_requires_exactly_one_valid_row():
    rows = [{"album_id": 10}, {"album_id": 11}]

    def event(*selected):
        return SimpleNamespace(selection=SimpleNamespace(rows=list(selected)))

    assert selected_album_id(event(1), rows) == 11
    assert selected_album_id(event(), rows) is None
    assert selected_album_id(event(0, 1), rows) is None
    assert selected_album_id(event(5), rows) is None


def test_sign_in_opens_browse_and_sign_out_returns_to_sign_in(fake_db, monkeypatch):
    monkeypatch.setattr(
        services,
        "authenticate",
        lambda email, password: USER
        if (email, password) == ("user@example.com", "valid password")
        else None,
    )
    app = AppTest.from_file(APP, default_timeout=10).run()
    assert not app.exception
    app.text_input[0].set_value("user@example.com")
    app.text_input[1].set_value("valid password")
    button(app, "Sign in").click().run()

    assert not app.exception
    assert app.session_state["user"]["id"] == 42
    assert [h.value for h in app.header] == ["Browse albums"]
    assert any("Same Name" in m.value for m in app.sidebar.markdown)

    button(app, "Sign out").click().run()
    assert not app.exception
    assert "user" not in app.session_state
    assert any(b.label == "Sign in" for b in app.button)


def test_browse_shows_each_album_once_with_release_details(fake_db):
    fake_db.search_rows = [search_row(7)]
    app = signed_in_app().run()

    assert not app.exception
    assert not app.warning
    table = app.dataframe[0].value
    assert table["title"].tolist() == ["Revolver"]
    assert table["first_release_date"].tolist() == ["1966"]
    assert table["release_count"].tolist() == [2]
    assert "Showing 1 album" in app.markdown[0].value
    # Nothing is selected, so no detail panel is requested.
    assert all(sql != ALBUM_DETAIL for sql, _ in fake_db.reads)


def test_browse_empty_results_offer_guidance(fake_db):
    app = signed_in_app().run()

    assert not app.exception
    assert not app.dataframe
    assert "No albums match" in app.info[0].value


def test_browse_pages_through_results_and_search_returns_to_first_page(fake_db):
    fake_db.search_rows = [search_row(i) for i in range(25)]
    app = signed_in_app().run()
    assert button(app, "Previous").disabled

    button(app, "Next").click().run()
    assert app.session_state["browse_page"] == 2
    assert fake_db.reads[-1][1][-2:] == [25, 25]
    assert not button(app, "Previous").disabled

    app.text_input[0].set_value("Revolver")
    button(app, "Search").click().run()
    assert app.session_state["browse_page"] == 1
    assert fake_db.reads[-1][1] == [
        "%Revolver%", "%Revolver%", "1900-01-01", "2026-12-31", 25, 0,
    ]


def test_reset_restores_default_filters(fake_db):
    fake_db.search_rows = [search_row(1)]
    app = signed_in_app().run()
    app.text_input[0].set_value("Revolver")
    app.slider[0].set_range(1960, 1970)
    button(app, "Search").click().run()
    assert app.session_state["search_text"] == "Revolver"
    assert app.session_state["year_bounds"] == (1960, 1970)

    button(app, "Reset").click().run()

    assert not app.exception
    assert app.session_state["search_text"] == ""
    assert app.session_state["year_bounds"] == (1900, 2026)
    assert app.session_state["browse_page"] == 1


def test_filters_survive_visiting_another_page(fake_db):
    script = """
import streamlit as st
from interface.views import browse, history

browse.keep_filters()
if st.session_state.get("page") == "history":
    history.render()
else:
    browse.render()
"""
    fake_db.search_rows = [search_row(1)]
    app = AppTest.from_string(script, default_timeout=10)
    app.session_state["user"] = USER
    app.run()
    app.text_input[0].set_value("Revolver")
    button(app, "Search").click().run()

    app.session_state["page"] = "history"
    app.run()
    assert [h.value for h in app.header] == ["My listening"]
    app.session_state["page"] = "browse"
    app.run()

    assert [h.value for h in app.header] == ["Browse albums"]
    assert app.text_input[0].value == "Revolver"


def test_album_detail_shows_releases_metrics_and_personal_activity(fake_db):
    app = AppTest.from_string(DETAIL_SCRIPT, default_timeout=10).run()

    assert not app.exception
    assert app.subheader[0].value == "Revolver"
    captions = [c.value for c in app.caption]
    assert "The Beatles · Album · First released 1966-08-05" in captions
    assert "Genres: psychedelia, rock" in captions
    assert "2 listens · rated 4/5 · in your library (favorite)" in captions
    metrics = {m.label: m.value for m in app.metric}
    assert metrics == {
        "Releases": "2",
        "Average rating": "4.50",
        "Listens": "5",
        "In libraries": "3",
    }
    releases = app.dataframe[0].value
    assert releases["title"].tolist() == ["Revolver", "Revolver (US)"]
    assert releases["date"].tolist() == ["1966-08-05", "1966 (precision unknown)"]
    links = releases["musicbrainz"].tolist()
    assert links[0] == "https://musicbrainz.org/release/release-uk"
    assert pd.isna(links[1])
    assert (ALBUM_DETAIL, (7,)) in fake_db.reads
    assert (ALBUM_RELEASES, (7,)) in fake_db.reads
    assert (USER_ALBUM_ACTIVITY, (42, 7) * 4) in fake_db.reads


def test_album_detail_for_a_missing_album_warns(fake_db):
    fake_db.results[ALBUM_DETAIL] = []
    app = AppTest.from_string(DETAIL_SCRIPT, default_timeout=10).run()

    assert not app.exception
    assert app.warning[0].value == "That album no longer exists."


def test_record_listening_from_the_detail_panel(fake_db, monkeypatch):
    recorded = []
    monkeypatch.setattr(services, "record_listening", lambda *args: recorded.append(args))
    app = AppTest.from_string(DETAIL_SCRIPT, default_timeout=10).run()
    next(s for s in app.selectbox if s.label == "Rating (optional)").set_value(4)
    app.date_input[0].set_value(date(2026, 1, 2))
    app.checkbox[0].set_value(True)

    button(app, "Record listening").click().run()

    assert not app.exception
    assert recorded == [(42, 7, datetime(2026, 1, 2), None, True, 4)]
    assert app.success[0].value == (
        "Recorded Revolver. This album now has 6 listening instance(s)."
    )


def test_listening_medium_defaults_to_no_medium_and_maps_names_to_ids(fake_db, monkeypatch):
    fake_db.results[OPTION_QUERIES["mediums"]] = [
        {"id": 5, "name": '12" Vinyl'},
        {"id": 2, "name": "CD"},
    ]
    recorded = []
    monkeypatch.setattr(services, "record_listening", lambda *args: recorded.append(args))
    app = AppTest.from_string(DETAIL_SCRIPT, default_timeout=10).run()
    medium = next(s for s in app.selectbox if s.label == "Medium")
    assert medium.options == ["No medium", '12" Vinyl', "CD"]
    assert medium.value == "No medium"

    medium.set_value("CD")
    button(app, "Record listening").click().run()

    assert recorded[0][3] == 2


def test_record_listening_failures_are_reported_without_a_traceback(fake_db, monkeypatch):
    def fail(*args):
        raise ValueError("User no longer exists.")

    monkeypatch.setattr(services, "record_listening", fail)
    app = AppTest.from_string(DETAIL_SCRIPT, default_timeout=10).run()
    button(app, "Record listening").click().run()
    assert not app.exception
    assert app.error[0].value == "User no longer exists."

    def explode(*args):
        raise RuntimeError("database password in message")

    monkeypatch.setattr(services, "record_listening", explode)
    button(app, "Record listening").click().run()
    assert not app.exception
    assert app.error[0].value == "Could not record the listening."
    assert not app.success


def test_add_album_to_library_from_the_detail_panel(fake_db):
    fake_db.results[USER_ALBUM_ACTIVITY] = [
        {"rating": None, "listen_count": 0, "is_favorite": None, "in_library": 0}
    ]
    app = AppTest.from_string(DETAIL_SCRIPT, default_timeout=10).run()
    assert "0 listens · not rated · not in your library" in [c.value for c in app.caption]
    app.date_input[1].set_value(date(2026, 2, 3))
    app.checkbox[1].set_value(True)

    button(app, "Add to library").click().run()

    assert not app.exception
    assert fake_db.writes == [(UPSERT_LIBRARY_INSTANCE, (42, 7, date(2026, 2, 3), True))]
    assert app.success[0].value == "Revolver is in your library. It is now in 4 libraries."


def test_library_form_only_updates_the_favorite_when_already_in_the_library(fake_db):
    app = AppTest.from_string(DETAIL_SCRIPT, default_timeout=10).run()
    assert len(app.date_input) == 1
    assert app.checkbox[1].value is True
    app.checkbox[1].set_value(False)

    button(app, "Update favorite").click().run()

    assert not app.exception
    assert len(fake_db.writes) == 1
    sql, params = fake_db.writes[0]
    assert sql == UPSERT_LIBRARY_INSTANCE
    assert params[:2] == (42, 7) and params[3] is False


def test_history_and_library_pages_are_scoped_to_the_signed_in_user(fake_db):
    fake_db.results[LISTENING_HISTORY] = [
        {
            "id": 1, "user": "Same Name", "album": "Revolver", "artist": "The Beatles",
            "listened_at": datetime(2026, 1, 1), "medium": "CD", "first_listen": 1,
            "first_listened_at": datetime(2026, 1, 1), "listen_number": 1,
            "total_listens": 1, "rating": 4,
        }
    ]
    fake_db.results[LIBRARY_HISTORY] = [
        {
            "id": 9, "user": "Same Name", "album": "Revolver", "artist": "The Beatles",
            "date_added": date(2026, 1, 1), "is_favorite": 0, "total_listens": 1, "rating": 4,
        }
    ]
    history = AppTest.from_string(
        "from interface.views import history\nhistory.render()", default_timeout=10
    )
    history.session_state["user"] = USER
    history.run()
    library = AppTest.from_string(
        "from interface.views import library\nlibrary.render()", default_timeout=10
    )
    library.session_state["user"] = USER
    library.run()

    assert not history.exception and not library.exception
    assert history.dataframe[0].value["album"].tolist() == ["Revolver"]
    assert (LISTENING_HISTORY, (42, 100)) in fake_db.reads
    assert (LIBRARY_HISTORY, (42, 100)) in fake_db.reads

    button(library, "Remove album").click().run()
    assert fake_db.writes == [(DELETE_LIBRARY_INSTANCE, (9, 42))]
