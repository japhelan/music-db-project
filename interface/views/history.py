import pandas as pd
import streamlit as st

from interface import db
from interface.queries import LISTENING_HISTORY


def render():
    st.header("My listening")
    rows = db.fetch_all(LISTENING_HISTORY, (st.session_state.user["id"], 100))
    if not rows:
        st.info(
            "No listening instances recorded for your account. "
            "Open an album from Browse to record one."
        )
        return

    history = pd.DataFrame(rows)
    history["listened_at"] = pd.to_datetime(history["listened_at"]).dt.date
    history["first_listened_at"] = pd.to_datetime(history["first_listened_at"]).dt.date
    history["first_listen"] = history["first_listen"].astype(bool)
    st.dataframe(
        history,
        hide_index=True,
        column_config={
            "id": st.column_config.NumberColumn("Listening ID", width="small"),
            "user": st.column_config.TextColumn("User"),
            "album": st.column_config.TextColumn("Album"),
            "artist": st.column_config.TextColumn("Artist"),
            "listened_at": st.column_config.DateColumn("Listened at", format="YYYY-MM-DD"),
            "medium": st.column_config.TextColumn("Medium"),
            "first_listen": st.column_config.CheckboxColumn("First listen"),
            "first_listened_at": st.column_config.DateColumn(
                "First listened at", format="YYYY-MM-DD"
            ),
            "listen_number": st.column_config.NumberColumn(
                "Listen #",
                width="small",
                help="Which listen of this album this was for the user",
            ),
            "rating": st.column_config.NumberColumn(
                "Rating", width="small", format="%d", help="The user's rating for this album"
            ),
            "total_listens": st.column_config.NumberColumn(
                "Total listens",
                width="small",
                help="Times this user has listened to this album",
            ),
        },
    )
