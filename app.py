"""Streamlit entry point for the AI Study Planner."""

from __future__ import annotations

import secrets
import sqlite3

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

import admin_pages
import database as db
import user_pages


st.set_page_config(page_title="Studyflow · AI Study Planner", page_icon="✦", layout="wide")


def _bootstrap_admin_credentials() -> tuple[str | None, str | None]:
    try:
        has_email = "bootstrap_admin_email" in st.secrets
    except StreamlitSecretNotFoundError:
        return None, None
    has_password = "bootstrap_admin_password" in st.secrets
    if not has_email and not has_password:
        return None, None
    if not has_email or not has_password:
        raise RuntimeError("Configure both bootstrap_admin_email and bootstrap_admin_password in Streamlit secrets.")
    email = str(st.secrets["bootstrap_admin_email"]).strip()
    password = str(st.secrets["bootstrap_admin_password"])
    if not email or len(password) < 12:
        raise RuntimeError("The bootstrap admin email is required and its password must be at least 12 characters.")
    return email, password


db.init_db(*_bootstrap_admin_credentials())

dark_mode = bool(st.session_state.get("user", {}).get("dark_mode", False))
theme_style = """
<style>
    :root { --ink:#e7ebf5; --muted:#a3aec2; --line:#31394a; --accent:#91a0ff; --wash:#222a39; }
    [data-testid="stAppViewContainer"], [data-testid="stHeader"] { background:#171d29; color:#e7ebf5; }
    [data-testid="stSidebar"] { background:#1b2230; border-right:1px solid #31394a; }
    h1,h2,h3 { color:#e7ebf5; }
    [data-testid="stMetric"] { background:#222a39; border-color:#31394a; }
    div[data-testid="stForm"] { border-color:#31394a; }
    [data-testid="stMarkdownContainer"] p, label { color:#d5dced; }
</style>
""" if dark_mode else ""
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@500;600;700;800&display=swap');
    :root { --ink:#17243a; --muted:#758198; --line:#e8ecf3; --accent:#5666d8; --wash:#f6f7fb; }
    html, body, [class*="css"] { font-family:'DM Sans',sans-serif; }
    h1,h2,h3 { font-family:'Manrope',sans-serif; letter-spacing:-.035em; color:var(--ink); }
    .block-container { max-width:1420px; padding-top:2rem; padding-bottom:3rem; }
    [data-testid="stSidebar"] { border-right:1px solid var(--line); }
    [data-testid="stMetric"] { background:var(--wash); border:1px solid var(--line); padding:18px 20px; border-radius:16px; }
    [data-testid="stMetricLabel"] { color:var(--muted); font-weight:600; }
    div.stButton > button { border-radius:10px; font-weight:600; }
    div[data-testid="stForm"] { border:1px solid var(--line); border-radius:16px; padding:22px; }
    .eyebrow { color:#6875d6; font-size:.77rem; text-transform:uppercase; font-weight:700; letter-spacing:.12em; }
    .muted { color:#758198; }
    </style>
    """,
    unsafe_allow_html=True,
)
if theme_style:
    st.markdown(theme_style, unsafe_allow_html=True)


def auth_page() -> None:
    left, main, right = st.columns([1, 1.25, 1])
    with main:
        st.markdown("<div class='eyebrow'>STUDYFLOW · YOUR SPACE TO GROW</div>", unsafe_allow_html=True)
        st.title("Make room for your best work.")
        st.write("A thoughtful study routine, built around you.")
        tab_login, tab_register, tab_forgot = st.tabs(["Log in", "Create account", "Forgot password"])
        with tab_login:
            with st.form("login_form"):
                email = st.text_input("Email", placeholder="you@example.com")
                password = st.text_input("Password", type="password")
                submit = st.form_submit_button("Log in", type="primary", use_container_width=True)
            if submit:
                user = db.authenticate(email, password)
                if user:
                    st.session_state.user = user
                    st.rerun()
                st.error("We couldn't sign you in. Check your details or contact your administrator.")
        with tab_register:
            with st.form("register_form"):
                name = st.text_input("Your name")
                email = st.text_input("Email address", key="register_email")
                password = st.text_input("Password (at least 8 characters)", type="password", key="register_password")
                confirm = st.text_input("Confirm password", type="password")
                submit = st.form_submit_button("Create student account", type="primary", use_container_width=True)
            if submit:
                if not name.strip() or "@" not in email:
                    st.error("Enter your name and a valid email address.")
                elif len(password) < 8:
                    st.error("Use a password with at least 8 characters.")
                elif password != confirm:
                    st.error("The passwords don't match.")
                else:
                    try:
                        db.register_user(name, email, password)
                        st.success("Account created. You can now log in.")
                    except sqlite3.IntegrityError:
                        st.error("An account already exists for that email.")
        with tab_forgot:
            st.caption("Local demo mode: a single-use reset token is shown here instead of being emailed.")
            with st.form("forgot_form"):
                email = st.text_input("Account email", key="forgot_email")
                submit = st.form_submit_button("Create reset token")
            if submit:
                if db.query("SELECT id FROM users WHERE email=?", (email.strip(),)):
                    token = secrets.token_urlsafe(8)
                    db.set_reset_token(email, token)
                    st.session_state.reset_email = email.strip()
                    st.session_state.reset_token_display = token
                else:
                    st.error("No account found for that email.")
            if st.session_state.get("reset_token_display"):
                st.info(f"Your local reset token: `{st.session_state.reset_token_display}`")
                with st.form("reset_form"):
                    token = st.text_input("Reset token")
                    password = st.text_input("New password (at least 8 characters)", type="password")
                    submit = st.form_submit_button("Reset password", type="primary")
                if submit:
                    if len(password) < 8:
                        st.error("Use a password with at least 8 characters.")
                    elif db.consume_reset_token(st.session_state.reset_email, token):
                        user = db.query("SELECT id FROM users WHERE email=?", (st.session_state.reset_email,))[0]
                        db.update_password(user["id"], password)
                        st.session_state.pop("reset_token_display", None)
                        st.success("Password updated. Log in with your new password.")
                    else:
                        st.error("That token is invalid or expired.")
        st.caption("Create a student account to get started. Admin access is provisioned by the app owner.")


def main() -> None:
    if not st.session_state.get("user"):
        auth_page()
        return
    user = st.session_state.user
    current = db.query("SELECT blocked FROM users WHERE id=?", (user["id"],))
    if not current or current[0]["blocked"]:
        st.session_state.clear()
        st.error("This account is unavailable. Please contact an administrator.")
        st.stop()
    with st.sidebar:
        st.markdown("## ✦ Studyflow")
        st.caption(f"{user['name']} · {user['role'].title()}")
        if st.button("Log out", use_container_width=True):
            st.session_state.clear()
            st.rerun()
        st.divider()
        panel = st.radio("Workspace", ["Student panel", "Admin panel"] if user["role"] == "admin" else ["Student panel"], label_visibility="collapsed")
    if panel == "Admin panel" and user["role"] == "admin":
        admin_pages.render_admin_panel(user)
    else:
        user_pages.render_user_panel(user)


main()
