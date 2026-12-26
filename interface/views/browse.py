import hashlib

import pandas as pd
import streamlit as st

from interface import data
from interface.formatting import format_release_date
from interface.queries import OPTION_QUERIES, build_search_query
from interface.views.album_detail import render_album_detail

PAGE_SIZE = 25
YEAR_MIN, YEAR_MAX = 1900, 2026
DEFAULT_FILTERS = {
    "search_text": "",
    "selected_genres": [],
    "selected_countries": [],
    "selected_labels": [],
    "year_bounds": (YEAR_MIN, YEAR_MAX),
    "min_rating": 0.0,
}
# Streamlit drops widget state for widgets that are not drawn on the current page,
# so keep_filters() re-assigns these keys on every run to keep the filters when
# the user visits another page and comes back.
PERSISTED_KEYS = (*DEFAULT_FILTERS, "browse_page")


def keep_filters():
    """Re-assign the filter state so it survives visits to other pages."""
    for key in PERSISTED_KEYS:
        if key in st.session_state:
            st.session_state[key] = st.session_state[key]


def selected_album_id(event, rows):
    """Return the album id of the single selected table row, if there is one."""
    selected = event.selection.rows
    if len(selected) != 1 or selected[0] >= len(rows):
        return None
    return rows[selected[0]]["album_id"]


def results_frame(rows):
    return pd.DataFrame(
        [
            {
                **{
                    key: value
                    for key, value in row.items()
                    if key != "first_release_date_precision"
                },
                "first_release_date": format_release_date(
                    row["first_release_date"], row["first_release_date_precision"]
                ),
            }
            for row in rows
        ]
    )


def reset_filters():
    for key, value in DEFAULT_FILTERS.items():
        st.session_state[key] = value
    st.session_state.browse_page = 1


def go_to_first_page():
    st.session_state.browse_page = 1


def change_page(delta):
    st.session_state.browse_page += delta


def render():
    st.header("Browse albums")
    for key, value in DEFAULT_FILTERS.items():
        st.session_state.setdefault(key, value)
    st.session_state.setdefault("browse_page", 1)

    genres = {
        row["genre_name"]: row["id"]
        for row in data.get_options(OPTION_QUERIES["genres"])
    }
    countries = {
        row["name"]: row["id"] for row in data.get_options(OPTION_QUERIES["countries"])
    }
    labels = {
        row["name"]: row["id"] for row in data.get_options(OPTION_QUERIES["labels"])
    }

    with st.expander("Search and filters", expanded=True):
        with st.form("album_filter_form", border=False):
            st.text_input(
                "Title or artist",
                key="search_text",
                placeholder="e.g. Revolver or The Beatles",
            )
            genre_column, country_column, label_column = st.columns(3)
            genre_column.multiselect(
                "Genres", options=sorted(genres), key="selected_genres"
            )
            country_column.multiselect(
                "Artist countries", options=sorted(countries), key="selected_countries"
            )
            label_column.multiselect(
                "Labels", options=sorted(labels), key="selected_labels"
            )
            year_column, rating_column = st.columns(2)
            year_column.slider(
                "First release year",
                min_value=YEAR_MIN,
                max_value=YEAR_MAX,
                key="year_bounds",
            )
            rating_column.slider(
                "Minimum average rating", 0.0, 5.0, step=0.5, key="min_rating"
            )
            search_column, reset_column, _ = st.columns([1, 1, 4])
            search_column.form_submit_button(
                "Search", type="primary", on_click=go_to_first_page
            )
            reset_column.form_submit_button("Reset", on_click=reset_filters)

    page = st.session_state.browse_page
    year_start, year_end = st.session_state.year_bounds
    min_rating = st.session_state.min_rating
    sql, params = build_search_query(
        search_text=st.session_state.search_text,
        genre_ids=[genres[name] for name in st.session_state.selected_genres],
        country_ids=[countries[name] for name in st.session_state.selected_countries],
        label_ids=[labels[name] for name in st.session_state.selected_labels],
        year_start=year_start,
        year_end=year_end,
        min_rating=min_rating if min_rating > 0 else None,
        limit=PAGE_SIZE,
        offset=(page - 1) * PAGE_SIZE,
    )
    with st.spinner("Searching albums..."):
        rows = data.get_search_results(sql, params)

    summary_column, previous_column, next_column = st.columns([2, 1, 1])
    summary_column.markdown(
        f"**Showing {len(rows)} album{'' if len(rows) == 1 else 's'}** · page {page}"
        if rows
        else "**No albums**"
    )
    previous_column.button(
        "Previous",
        disabled=page == 1,
        on_click=change_page,
        args=(-1,),
        width="stretch",
    )
    next_column.button(
        "Next",
        disabled=len(rows) < PAGE_SIZE,
        on_click=change_page,
        args=(1,),
        width="stretch",
    )

    if not rows:
        st.info("No albums match the selected filters. Try widening them or resetting.")
        return

    st.caption("Select a row to see the album's releases and record your activity.")
    # A new key per query clears the selection when the results change.
    results_key = (
        "results_" + hashlib.md5(repr((sql, params)).encode()).hexdigest()[:12]
    )
    event = st.dataframe(
        results_frame(rows),
        hide_index=True,
        height=400,
        key=results_key,
        on_select="rerun",
        selection_mode="single-row",
        column_config={
            "title": st.column_config.TextColumn("Title", width="large"),
            "artists": st.column_config.TextColumn("Artists"),
            "primary_type": st.column_config.TextColumn("Type", width="small"),
            "first_release_date": st.column_config.TextColumn("First released"),
            "release_count": st.column_config.NumberColumn("Releases", width="small"),
            "labels": st.column_config.TextColumn("Labels"),
            "countries": st.column_config.TextColumn("Artist countries"),
            "genres": st.column_config.TextColumn("Genres"),
            "average_rating": st.column_config.NumberColumn(
                "Average rating", format="%.2f"
            ),
            "listen_count": st.column_config.NumberColumn("Listens", width="small"),
            "album_id": st.column_config.NumberColumn("Album ID", width="small"),
        },
    )

    album_id = selected_album_id(event, rows)
    if album_id is not None:
        render_album_detail(album_id, st.session_state.user)
