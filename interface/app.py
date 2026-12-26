import logging

import streamlit as st

from interface import db
from interface.views import auth, browse, history, library

LOGGER = logging.getLogger(__name__)

st.set_page_config(page_title="Music Database", page_icon=":musical_note:", layout="wide")


@st.cache_resource
def database_connection_check():
    db.fetch_all("SELECT 1")
    return True


try:
    database_connection_check()
except Exception:
    LOGGER.exception("Database connection check failed")
    st.error("Unable to connect to MySQL. Check the database service and credentials.")
    st.stop()

if "user" not in st.session_state:
    auth.render()
    st.stop()

# Keep the Browse filters while another page is shown.
browse.keep_filters()

navigation = st.navigation(
    [
        st.Page(
            browse.render,
            title="Browse",
            icon=":material/search:",
            url_path="browse",
            default=True,
        ),
        st.Page(
            history.render,
            title="My listening",
            icon=":material/headphones:",
            url_path="listening",
        ),
        st.Page(
            library.render,
            title="My library",
            icon=":material/library_music:",
            url_path="library",
        ),
    ]
)

with st.sidebar:
    st.write(f"Signed in as **{st.session_state.user['name']}**")
    if st.button("Sign out", width="stretch"):
        st.session_state.clear()
        st.rerun()

navigation.run()
