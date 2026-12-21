from pathlib import Path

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
