import pandas as pd
import streamlit as st

from db import fetch_all
from queries import OPTION_QUERIES, build_search_query


st.set_page_config(page_title="Music Database", page_icon=":musical_note:", layout="wide")


@st.cache_resource
def database_connection_check():
    fetch_all("SELECT 1")
    return True


@st.cache_data(ttl=300)
def get_options(query):
    return fetch_all(query)


st.title("Music Database")
st.caption("Search and filter albums from the MySQL music database.")

try:
    database_connection_check()
except Exception as exc:
    st.error("Unable to connect to MySQL. Check the database service and credentials.")
    st.code(str(exc))
    st.stop()

genre_rows = get_options(OPTION_QUERIES["genres"])
country_rows = get_options(OPTION_QUERIES["countries"])
label_rows = get_options(OPTION_QUERIES["labels"])

genre_names = {row["genre_name"]: row["id"] for row in genre_rows}
country_names = {row["name"]: row["id"] for row in country_rows}
label_names = {row["name"]: row["id"] for row in label_rows}

with st.sidebar:
    st.header("Filters")
    search_text = st.text_input("Title or artist", key="search_text")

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

page_size = 25
if "page" not in st.session_state:
    st.session_state.page = 1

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

rows = fetch_all(sql, params)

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
        pd.DataFrame(rows),
        use_container_width=True,
        hide_index=True,
        column_config={
            "album_id": st.column_config.NumberColumn("Album ID", width="small"),
            "title": st.column_config.TextColumn("Title", width="large"),
            "release_date": st.column_config.DateColumn("Release date"),
            "label": st.column_config.TextColumn("Label"),
            "artists": st.column_config.TextColumn("Artists"),
            "genres": st.column_config.TextColumn("Genres"),
            "average_rating": st.column_config.NumberColumn(
                "Average rating",
                format="%.2f",
            ),
        },
    )
else:
    st.info("No albums match the selected filters.")
