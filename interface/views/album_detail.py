import logging
from datetime import datetime

import pandas as pd
import streamlit as st

from interface import data, db, services
from interface.formatting import format_release_date
from interface.queries import (
    ALBUM_DETAIL,
    ALBUM_LIBRARY_COUNT,
    ALBUM_LISTENING_COUNT,
    ALBUM_RELEASES,
    OPTION_QUERIES,
    UPSERT_LIBRARY_INSTANCE,
    USER_ALBUM_ACTIVITY,
)

LOGGER = logging.getLogger(__name__)
FLASH_KEY = "album_flash"
MUSICBRAINZ_RELEASE_URL = "https://musicbrainz.org/release/{}"


def render_album_detail(album_id, user):
    album = next(iter(db.fetch_all(ALBUM_DETAIL, (album_id,))), None)
    if album is None:
        st.warning("That album no longer exists.")
        return
    releases = db.fetch_all(ALBUM_RELEASES, (album_id,))
    activity = db.fetch_all(USER_ALBUM_ACTIVITY, (user["id"], album_id) * 4)[0]

    with st.container(border=True):
        flash = st.session_state.pop(FLASH_KEY, None)
        if flash:
            st.success(flash)

        st.subheader(album["title"])
        st.caption(
            " · ".join(
                [
                    album["artists"] or "Unknown artist",
                    album["primary_type"] or "Unknown type",
                    "First released "
                    + format_release_date(
                        album["first_release_date"],
                        album["first_release_date_precision"],
                    ),
                ]
            )
        )
        if album["genres"]:
            st.caption(f"Genres: {album['genres']}")

        average = album["average_rating"]
        columns = st.columns(4)
        columns[0].metric("Releases", len(releases))
        columns[1].metric(
            "Average rating",
            f"{float(average):.2f}" if average is not None else "—",
            help=f"{album['rating_count']} rating(s) from all users",
        )
        columns[2].metric("Listens", album["listen_count"])
        columns[3].metric("In libraries", album["library_count"])

        st.markdown("**Releases**")
        if releases:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "title": row["title"],
                            "date": format_release_date(
                                row["release_date"], row["release_date_precision"]
                            ),
                            "country": row["country"],
                            "label": row["label"],
                            "musicbrainz": MUSICBRAINZ_RELEASE_URL.format(row["musicbrainz_id"])
                            if row["musicbrainz_id"]
                            else None,
                        }
                        for row in releases
                    ]
                ),
                hide_index=True,
                column_config={
                    "title": st.column_config.TextColumn("Release"),
                    "date": st.column_config.TextColumn("Date"),
                    "country": st.column_config.TextColumn("Country"),
                    "label": st.column_config.TextColumn("Label"),
                    "musicbrainz": st.column_config.LinkColumn(
                        "MusicBrainz", display_text="Open"
                    ),
                },
            )
        else:
            st.caption("No releases are linked to this album yet.")

        st.markdown("**Your activity**")
        st.caption(_activity_summary(activity))
        listening_column, library_column = st.columns(2)
        with listening_column:
            _listening_form(album, user)
        with library_column:
            _library_form(album, user, activity)


def _activity_summary(activity):
    listens = activity["listen_count"]
    parts = [f"{listens} listen{'' if listens == 1 else 's'}"]
    parts.append(
        f"rated {activity['rating']}/5" if activity["rating"] is not None else "not rated"
    )
    if activity["in_library"]:
        parts.append("in your library" + (" (favorite)" if activity["is_favorite"] else ""))
    else:
        parts.append("not in your library")
    return " · ".join(parts)


def _listening_form(album, user):
    # "No medium" first so it is the default rather than the alphabetically first medium.
    medium_ids = {row["name"]: row["id"] for row in data.get_options(OPTION_QUERIES["mediums"])}
    mediums = {"No medium": None, **dict(sorted(medium_ids.items()))}
    with st.form(f"listening_form_{album['id']}", clear_on_submit=True):
        st.markdown("Record a listen")
        medium_name = st.selectbox("Medium", options=list(mediums))
        listened_date = st.date_input("Listening date")
        rating = st.selectbox(
            "Rating (optional)",
            options=[None, 1, 2, 3, 4, 5],
            format_func=lambda score: "No rating" if score is None else str(score),
        )
        first_listen = st.checkbox("First listen")
        submitted = st.form_submit_button("Record listening", width="stretch")

    if not submitted:
        return
    try:
        services.record_listening(
            user["id"],
            album["id"],
            datetime.combine(listened_date, datetime.min.time()),
            mediums[medium_name],
            first_listen,
            rating,
        )
    except ValueError as exc:
        st.error(str(exc))
        return
    except Exception:
        LOGGER.exception("Could not record listening")
        st.error("Could not record the listening.")
        return
    data.clear_search_cache()
    count = db.fetch_all(ALBUM_LISTENING_COUNT, (album["id"],))[0]["listening_count"]
    st.session_state[FLASH_KEY] = (
        f"Recorded {album['title']}. This album now has {count} listening instance(s)."
    )
    st.rerun()


def _library_form(album, user, activity):
    in_library = bool(activity["in_library"])
    with st.form(f"library_form_{album['id']}", clear_on_submit=True):
        st.markdown("Your library")
        date_added = None if in_library else st.date_input("Date added")
        is_favorite = st.checkbox("Favorite", value=bool(activity["is_favorite"]))
        submitted = st.form_submit_button(
            "Update favorite" if in_library else "Add to library", width="stretch"
        )

    if not submitted:
        return
    try:
        db.execute_write(
            UPSERT_LIBRARY_INSTANCE,
            (user["id"], album["id"], date_added or datetime.now().date(), is_favorite),
        )
    except Exception:
        LOGGER.exception("Could not update library")
        st.error("Could not update your library.")
        return
    count = db.fetch_all(ALBUM_LIBRARY_COUNT, (album["id"],))[0]["library_count"]
    st.session_state[FLASH_KEY] = (
        f"{album['title']} is in your library. "
        f"It is now in {count} librar{'y' if count == 1 else 'ies'}."
    )
    st.rerun()
