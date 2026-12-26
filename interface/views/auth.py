import pymysql
import streamlit as st

from interface import services


def render():
    st.title("Music Database")
    st.caption("Search and filter albums from the MySQL music database.")
    sign_in_tab, register_tab = st.tabs(["Sign in", "Create account"])
    with sign_in_tab:
        with st.form("sign_in_form", clear_on_submit=True):
            email = st.text_input("Email", max_chars=100)
            password = st.text_input("Password", type="password", max_chars=1024)
            sign_in = st.form_submit_button("Sign in")
        if sign_in:
            user = services.authenticate(email, password)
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
                "Password (at least 12 characters)",
                type="password",
                max_chars=1024,
                key="register_password",
            )
            create_account = st.form_submit_button("Create account")
        if create_account:
            try:
                services.register_user(user_full_name, user_email, user_password)
                st.success("Account created. You can now sign in.")
            except ValueError as exc:
                st.error(str(exc))
            except pymysql.err.IntegrityError:
                st.error("Could not create account. Use a different email address.")
