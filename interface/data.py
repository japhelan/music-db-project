"""Cached reads shared by the pages.

Call `db.fetch_all` through the module so tests can replace it.
"""

import streamlit as st

from interface import db


@st.cache_data(ttl=300)
def get_options(query):
    return db.fetch_all(query)


@st.cache_data(ttl=60)
def get_search_results(sql, params):
    return db.fetch_all(sql, params)


def clear_search_cache():
    get_search_results.clear()
