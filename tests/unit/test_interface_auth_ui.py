from datetime import date
from pathlib import Path

import streamlit as st
from streamlit.testing.v1 import AppTest

from interface import db, services
from interface.queries import LIBRARY_HISTORY, LISTENING_HISTORY


def test_login_scopes_personal_views_and_sign_out(monkeypatch):
    calls = []

    def fetch_all(sql, params=None):
        calls.append((sql, params))
        return []

    monkeypatch.setattr(db, "fetch_all", fetch_all)
    monkeypatch.setattr(
        services, "authenticate",
        lambda email, password: {"id": 42, "name": "Same Name"}
        if (email, password) == ("user@example.com", "valid password") else None,
    )
    app = AppTest.from_file(Path("interface/app.py").resolve()).run()
    assert not app.exception
    app.text_input[0].set_value("user@example.com")
    app.text_input[1].set_value("valid password")
    app.button[0].click().run()
    assert not app.exception
    assert app.session_state["user"]["id"] == 42

    app.radio[0].set_value("Listening history").run()
    assert (LISTENING_HISTORY, (42, 100)) in calls
    app.radio[0].set_value("Library").run()
    assert (LIBRARY_HISTORY, (42, 100)) in calls

    next(button for button in app.button if button.label == "Sign out").click().run()
    assert not app.exception
    assert any(button.label == "Sign in" for button in app.button)


def test_album_search_and_selector_display_original_date_precision(monkeypatch):
    def fetch_all(sql, params=None):
        if "AS listen_count" in sql:
            return [{
                "album_id": 1, "title": "Precision", "primary_type": "Album",
                "first_release_date": date(2018, 1, 1),
                "first_release_date_precision": "year", "release_count": 3,
                "labels": None, "artists": "Artist", "countries": None, "genres": None,
                "average_rating": None, "listen_count": 0,
            }]
        if "WITH matching_albums" in sql:
            return [{
                "id": 1, "title": "Precision", "first_release_date": date(2018, 1, 1),
                "first_release_date_precision": "year", "artist": "Artist",
            }]
        return []

    st.cache_data.clear()
    st.cache_resource.clear()
    monkeypatch.setattr(db, "fetch_all", fetch_all)
    app = AppTest.from_file(Path("interface/app.py").resolve())
    app.session_state["user"] = {"id": 42, "name": "User"}
    app.run()
    assert not app.exception
    assert app.dataframe[0].value["first_release_date"].tolist() == ["2018"]
    assert app.dataframe[0].value["release_count"].tolist() == [3]

    next(field for field in app.text_input if field.label == "Album title or artist").set_value(
        "Precision"
    )
    next(button for button in app.button if button.label == "Find albums").click().run()
    assert not app.exception
    assert "Artist — Precision (2018, ID 1)" in app.selectbox[0].options
