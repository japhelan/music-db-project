from datetime import datetime
import logging

import pandas as pd
import pymysql
import streamlit as st

from interface.db import execute_write, fetch_all
from interface.formatting import format_release_date
from interface.queries import (
    DELETE_LIBRARY_INSTANCE,
    ALBUM_LIBRARY_COUNT,
    ALBUM_LISTENING_COUNT,
    LIBRARY_HISTORY,
    LISTENING_HISTORY,
    OPTION_QUERIES,
    UPSERT_LIBRARY_INSTANCE,
    build_album_lookup_query,
    build_search_query,
)
from interface.services import authenticate, record_listening, register_user

LOGGER = logging.getLogger(__name__)

st.set_page_config(
    page_title="Music Database", page_icon=":musical_note:", layout="wide"
)


@st.cache_resource
def database_connection_check():
    fetch_all("SELECT 1")
    return True


@st.cache_data(ttl=300)
def get_options(query):
    return fetch_all(query)


@st.cache_data(ttl=300)
def search_album_options(search_text, artist_text, offset):
    sql, params = build_album_lookup_query(
        search_text, artist_text=artist_text, limit=51, offset=offset
    )
    return fetch_all(sql, params)


@st.cache_data(ttl=60)
def get_search_results(sql, params):
    return fetch_all(sql, params)


st.title("Music Database")
st.caption("Search and filter albums from the MySQL music database.")

try:
    database_connection_check()
except Exception:
    LOGGER.exception("Database connection check failed")
    st.error("Unable to connect to MySQL. Check the database service and credentials.")
    st.stop()

if "user" not in st.session_state:
    sign_in_tab, register_tab = st.tabs(["Sign in", "Create account"])
    with sign_in_tab:
        with st.form("sign_in_form", clear_on_submit=True):
            email = st.text_input("Email", max_chars=100)
            password = st.text_input("Password", type="password", max_chars=1024)
            sign_in = st.form_submit_button("Sign in")
        if sign_in:
            user = authenticate(email, password)
            if user:
                st.session_state.user = user
                st.rerun()
            else:
                st.error("Invalid email or password.")
    with register_tab:
        with st.form("create_user_form", clear_on_submit=True):
            user_full_name = st.text_input("Name", max_chars=50)
            user_email = st.text_input("Email", max_chars=100, key="register_email")
            user_password = st.text_input(
                "Password (at least 12 characters)", type="password", max_chars=1024,
                key="register_password",
            )
            create_account = st.form_submit_button("Create account")
        if create_account:
            try:
                register_user(user_full_name, user_email, user_password)
                st.success("Account created. You can now sign in.")
            except ValueError as exc:
                st.error(str(exc))
            except pymysql.err.IntegrityError:
                st.error("Could not create account. Use a different email address.")
    st.stop()

current_user = st.session_state.user
with st.sidebar:
    st.write(f"Signed in as {current_user['name']} (ID {current_user['id']})")
    if st.button("Sign out"):
        st.session_state.clear()
        st.rerun()

genre_rows = get_options(OPTION_QUERIES["genres"])
country_rows = get_options(OPTION_QUERIES["countries"])
label_rows = get_options(OPTION_QUERIES["labels"])
medium_rows = get_options(OPTION_QUERIES["mediums"])

genre_names = {row["genre_name"]: row["id"] for row in genre_rows}
country_names = {row["name"]: row["id"] for row in country_rows}
label_names = {row["name"]: row["id"] for row in label_rows}
medium_names = {"No medium": None, **{row["name"]: row["id"] for row in medium_rows}}

with st.sidebar:
    st.header("Filters")
    if st.button("Reset filters", use_container_width=True):
        for key in (
            "search_text",
            "selected_genres",
            "selected_countries",
            "selected_labels",
            "year_bounds",
            "min_rating",
        ):
            st.session_state.pop(key, None)
        st.session_state.page = 1
        st.rerun()

    with st.form("album_filter_form"):
        search_text = st.text_input("Title or artist", key="search_text")
        search_submitted = st.form_submit_button("Search")

    if search_submitted:
        st.session_state.page = 1

    selected_genres = st.multiselect(
        "Genres",
        options=sorted(genre_names),
        key="selected_genres",
    )
    selected_countries = st.multiselect(
        "Countries",
        options=sorted(country_names),
        key="selected_countries",
    )
    selected_labels = st.multiselect(
        "Labels",
        options=sorted(label_names),
        key="selected_labels",
    )

    year_bounds = st.slider(
        "Release year",
        min_value=1900,
        max_value=2026,
        value=(1900, 2026),
        key="year_bounds",
    )
    min_rating = st.slider(
        "Minimum average rating",
        0.0,
        5.0,
        0.0,
        0.5,
        key="min_rating",
    )

    st.divider()
    st.subheader("Find an album")

    with st.form("album_lookup_form"):
        album_lookup_text = st.text_input(
            "Album title or artist",
            key="album_lookup_text",
        )
        album_lookup_artist = st.text_input(
            "Artist filter (optional)",
            key="album_lookup_artist",
        )
        album_lookup_submitted = st.form_submit_button("Find albums")

    if album_lookup_submitted:
        search_term = album_lookup_text.strip()
        st.session_state.album_lookup_search = search_term
        st.session_state.album_lookup_artist_filter = album_lookup_artist.strip()
        st.session_state.album_lookup_page = 0
        st.session_state.pop("selected_album_id", None)

    lookup_search = st.session_state.get("album_lookup_search", "")
    lookup_artist = st.session_state.get("album_lookup_artist_filter", "")
    lookup_page = st.session_state.get("album_lookup_page", 0)
    if album_lookup_submitted and not lookup_search:
        st.warning("Enter a title or artist to find an album.")

    album_search_results = (
        search_album_options(lookup_search, lookup_artist, lookup_page * 50)
        if lookup_search else []
    )
    if album_search_results:
        previous, next_page = st.columns(2)
        if previous.button("Previous albums", disabled=lookup_page == 0):
            st.session_state.album_lookup_page -= 1
            st.session_state.pop("selected_album_id", None)
            st.rerun()
        if next_page.button("Next albums", disabled=len(album_search_results) <= 50):
            st.session_state.album_lookup_page += 1
            st.session_state.pop("selected_album_id", None)
            st.rerun()
        st.caption(f"Album matches, page {lookup_page + 1}")

    album_options = {
        row["id"]: (
            f"{row['artist']} — {row['title']} "
            f"({format_release_date(row['first_release_date'], row['first_release_date_precision'])}, "
            f"ID {row['id']})"
        )
        for row in album_search_results[:50]
    }
    selected_album_id = None
    if album_options:
        selected_album_id = st.selectbox(
            "Album",
            options=list(album_options),
            format_func=lambda album_id: album_options[album_id],
            key="selected_album_id",
        )
    elif lookup_search:
        st.info("No albums matched that search.")
    else:
        st.caption("Search by title or artist to choose an album.")

    st.divider()
    st.subheader("Record listening")

    if selected_album_id is None:
        st.warning("Find and select an album before recording listens.")
    else:
        with st.form("listening_form", clear_on_submit=True):
            medium_name = st.selectbox("Medium", options=sorted(medium_names))
            listened_date = st.date_input("Listening date")
            rating = st.selectbox(
                "Rating (optional)",
                options=[None, 1, 2, 3, 4, 5],
                format_func=lambda score: "No rating" if score is None else str(score),
            )
            first_listen = st.checkbox("First listen")
            submitted = st.form_submit_button(
                "Record listening",
                use_container_width=True,
            )

        if submitted:
            listened_at = datetime.combine(listened_date, datetime.min.time())
            user_id = current_user["id"]
            album_id = selected_album_id
            album_label = album_options[album_id]
            record_listening(
                user_id, album_id, listened_at, medium_names[medium_name],
                first_listen, rating,
            )
            count = fetch_all(
                ALBUM_LISTENING_COUNT,
                (album_id,),
            )[
                0
            ]["listening_count"]
            get_search_results.clear()
            st.success(
                f"Recorded {album_label} for {current_user['name']}. "
                f"This album now has {count} listening instance(s)."
            )

    st.divider()
    st.subheader("Add to library")

    if selected_album_id is not None:
        with st.form("library_form", clear_on_submit=True):
            date_added = st.date_input("Date added")
            is_favorite = st.checkbox("Favorite")
            library_submitted = st.form_submit_button(
                "Add to library",
                use_container_width=True,
            )

        if library_submitted:
            album_label = album_options[selected_album_id]
            execute_write(
                UPSERT_LIBRARY_INSTANCE,
                (
                    current_user["id"],
                    selected_album_id,
                    date_added,
                    is_favorite,
                ),
            )
            library_count = fetch_all(
                ALBUM_LIBRARY_COUNT,
                (selected_album_id,),
            )[0]["library_count"]
            st.success(
                f"{album_label} is in your library. "
                f"It is now in {library_count} librar{'y' if library_count == 1 else 'ies'}."
            )
    else:
        st.warning("Find an album before using your library.")

page_size = 25
if "page" not in st.session_state:
    st.session_state.page = 1

page_view = st.radio(
    "View",
    ["Album search", "Listening history", "Library"],
    horizontal=True,
    key="active_view",
)

if page_view == "Album search":
    sql, params = build_search_query(
        search_text=search_text,
        genre_ids=[genre_names[name] for name in selected_genres],
        country_ids=[country_names[name] for name in selected_countries],
        label_ids=[label_names[name] for name in selected_labels],
        year_start=year_bounds[0],
        year_end=year_bounds[1],
        min_rating=min_rating if min_rating > 0 else None,
        limit=page_size,
        offset=(st.session_state.page - 1) * page_size,
    )
    rows = get_search_results(sql, params)

    col_count, col_prev, col_next = st.columns([4, 1, 1])
    with col_count:
        st.markdown(f"**{len(rows)} albums**")
    with col_prev:
        if st.button("Previous", disabled=st.session_state.page == 1):
            st.session_state.page -= 1
            st.rerun()
    with col_next:
        if st.button("Next", disabled=len(rows) < page_size):
            st.session_state.page += 1
            st.rerun()

    if rows:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        **{key: value for key, value in row.items()
                           if key != "first_release_date_precision"},
                        "first_release_date": format_release_date(
                            row["first_release_date"],
                            row["first_release_date_precision"],
                        ),
                    }
                    for row in rows
                ]
            ),
            use_container_width=True,
            hide_index=True,
            column_config={
                "album_id": st.column_config.NumberColumn("Album ID", width="small"),
                "title": st.column_config.TextColumn("Title", width="large"),
                "primary_type": st.column_config.TextColumn("Type", width="small"),
                "first_release_date": st.column_config.TextColumn("First released"),
                "release_count": st.column_config.NumberColumn(
                    "Releases", width="small"
                ),
                "labels": st.column_config.TextColumn("Labels"),
                "artists": st.column_config.TextColumn("Artists"),
                "countries": st.column_config.TextColumn("Artist countries"),
                "genres": st.column_config.TextColumn("Genres"),
                "average_rating": st.column_config.NumberColumn(
                    "Average rating",
                    format="%.2f",
                ),
                "listen_count": st.column_config.NumberColumn(
                    "Listens",
                    width="small",
                ),
            },
        )
    else:
        st.info("No albums match the selected filters.")

elif page_view == "Listening history":
    history_rows = fetch_all(
        LISTENING_HISTORY,
        (current_user["id"], 100),
    )
    if history_rows:
        history = pd.DataFrame(history_rows)
        history["listened_at"] = pd.to_datetime(history["listened_at"]).dt.date
        history["first_listened_at"] = pd.to_datetime(
            history["first_listened_at"]
        ).dt.date
        history["first_listen"] = history["first_listen"].astype(bool)
        st.dataframe(
            history,
            use_container_width=True,
            hide_index=True,
            column_config={
                "id": st.column_config.NumberColumn("Listening ID", width="small"),
                "user": st.column_config.TextColumn("User"),
                "album": st.column_config.TextColumn("Album"),
                "artist": st.column_config.TextColumn("Artist"),
                "listened_at": st.column_config.DateColumn(
                    "Listened at",
                    format="YYYY-MM-DD",
                ),
                "medium": st.column_config.TextColumn("Medium"),
                "first_listen": st.column_config.CheckboxColumn("First listen"),
                "first_listened_at": st.column_config.DateColumn(
                    "First listened at",
                    format="YYYY-MM-DD",
                ),
                "listen_number": st.column_config.NumberColumn(
                    "Listen #",
                    width="small",
                    help="Which listen of this album this was for the user",
                ),
                "rating": st.column_config.NumberColumn(
                    "Rating",
                    width="small",
                    format="%d",
                    help="The user's rating for this album",
                ),
                "total_listens": st.column_config.NumberColumn(
                    "Total listens",
                    width="small",
                    help="Times this user has listened to this album",
                ),
            },
        )
    else:
        st.info("No listening instances recorded for your account.")

else:
    library_rows = fetch_all(
        LIBRARY_HISTORY,
        (current_user["id"], 100),
    )
    if library_rows:
        library = pd.DataFrame(library_rows)
        library["date_added"] = pd.to_datetime(library["date_added"]).dt.date
        library["is_favorite"] = library["is_favorite"].astype(bool)
        st.dataframe(
            library,
            use_container_width=True,
            hide_index=True,
            column_config={
                "id": st.column_config.NumberColumn("Library ID", width="small"),
                "user": st.column_config.TextColumn("User"),
                "album": st.column_config.TextColumn("Album"),
                "artist": st.column_config.TextColumn("Artist"),
                "date_added": st.column_config.DateColumn(
                    "Date added",
                    format="YYYY-MM-DD",
                ),
                "is_favorite": st.column_config.CheckboxColumn("Favorite"),
                "total_listens": st.column_config.NumberColumn(
                    "Total listens",
                    width="small",
                    help="Times this user has listened to this album",
                ),
                "rating": st.column_config.NumberColumn(
                    "Rating",
                    width="small",
                    format="%d",
                    help="The user's rating for this album",
                ),
            },
        )
        removal_options = {
            f"{row['user']} — {row['artist'] or 'Unknown artist'} — {row['album']} "
            f"(#{row['id']})": row["id"]
            for row in library_rows
        }
        with st.form("remove_library_form", clear_on_submit=True):
            removal_label = st.selectbox(
                "Remove from library",
                options=list(removal_options),
            )
            remove_submitted = st.form_submit_button("Remove album")
        if remove_submitted:
            execute_write(
                DELETE_LIBRARY_INSTANCE,
                (removal_options[removal_label], current_user["id"]),
            )
            st.rerun()
    else:
        st.info("No albums in your library.")
