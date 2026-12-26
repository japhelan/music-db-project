import pandas as pd
import streamlit as st

from interface import db
from interface.queries import DELETE_LIBRARY_INSTANCE, LIBRARY_HISTORY


def render():
    st.header("My library")
    user_id = st.session_state.user["id"]
    rows = db.fetch_all(LIBRARY_HISTORY, (user_id, 100))
    if not rows:
        st.info("No albums in your library. Open an album from Browse to add one.")
        return

    library = pd.DataFrame(rows)
    library["date_added"] = pd.to_datetime(library["date_added"]).dt.date
    library["is_favorite"] = library["is_favorite"].astype(bool)
    st.dataframe(
        library,
        hide_index=True,
        column_config={
            "id": st.column_config.NumberColumn("Library ID", width="small"),
            "user": st.column_config.TextColumn("User"),
            "album": st.column_config.TextColumn("Album"),
            "artist": st.column_config.TextColumn("Artist"),
            "date_added": st.column_config.DateColumn("Date added", format="YYYY-MM-DD"),
            "is_favorite": st.column_config.CheckboxColumn("Favorite"),
            "total_listens": st.column_config.NumberColumn(
                "Total listens",
                width="small",
                help="Times this user has listened to this album",
            ),
            "rating": st.column_config.NumberColumn(
                "Rating", width="small", format="%d", help="The user's rating for this album"
            ),
        },
    )
    removal_options = {
        f"{row['artist'] or 'Unknown artist'} — {row['album']} (#{row['id']})": row["id"]
        for row in rows
    }
    with st.form("remove_library_form", clear_on_submit=True):
        removal_label = st.selectbox("Remove from library", options=list(removal_options))
        remove_submitted = st.form_submit_button("Remove album")
    if remove_submitted:
        db.execute_write(DELETE_LIBRARY_INSTANCE, (removal_options[removal_label], user_id))
        st.rerun()
