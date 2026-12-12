"""Administrator pages for Studyflow."""

from __future__ import annotations

from datetime import date, timedelta
from io import BytesIO

import pandas as pd
import plotly.express as px
import streamlit as st

import database as db


def _admin_dashboard() -> None:
    st.markdown("<div class='eyebrow'>PLATFORM OVERVIEW</div>", unsafe_allow_html=True)
    st.title("Admin dashboard")
    users = db.query("SELECT id,name,email,role,blocked,created_at FROM users")
    logs = db.query("SELECT user_id,studied_on,hours FROM study_logs")
    subjects = db.query("SELECT name,COUNT(*) AS total FROM subjects GROUP BY name ORDER BY total DESC")
    plans = db.query("SELECT COUNT(*) AS total FROM plans")[0]["total"]
    active_since = (date.today() - timedelta(days=7)).isoformat()
    active = len({row["user_id"] for row in db.query("SELECT DISTINCT user_id FROM study_logs WHERE studied_on>=?", (active_since,))})
    popular = ", ".join(s["name"] for s in subjects[:2]) or "No data yet"
    cols = st.columns(4)
    for column, label, value in zip(cols, ["Total users", "Active this week", "Study sessions", "Popular subjects"], [len(users), active, plans, popular]):
        column.metric(label, value)
    if logs:
        frame = pd.DataFrame(logs)
        frame["studied_on"] = pd.to_datetime(frame["studied_on"])
        daily = frame.groupby("studied_on", as_index=False)["hours"].sum()
        fig = px.area(daily, x="studied_on", y="hours", title="Study hours across the community", labels={"studied_on": "Date", "hours": "Hours"})
        fig.update_traces(line_color="#6674dd", fillcolor="rgba(102,116,221,.15)")
        fig.update_layout(plot_bgcolor="white", paper_bgcolor="white", margin=dict(l=12, r=12, t=48, b=12), height=330)
        st.plotly_chart(fig, use_container_width=True)
    if subjects:
        st.dataframe(pd.DataFrame(subjects).rename(columns={"name": "Subject", "total": "Students"}), hide_index=True, use_container_width=True)


def _users() -> None:
    st.title("User management")
    search = st.text_input("Search by name or email")
    filter_role = st.selectbox("Role filter", ["All", "student", "admin"])
    records = db.query("SELECT id,name,email,role,blocked,created_at FROM users ORDER BY created_at DESC")
    if search:
        records = [u for u in records if search.casefold() in u["name"].casefold() or search.casefold() in u["email"].casefold()]
    if filter_role != "All":
        records = [u for u in records if u["role"] == filter_role]
    if records:
        frame = pd.DataFrame(records)
        frame["blocked"] = frame["blocked"].map({0: "Active", 1: "Blocked"})
        st.dataframe(frame.rename(columns={"id": "ID", "name": "Name", "email": "Email", "role": "Role", "blocked": "Status", "created_at": "Joined"}), hide_index=True, use_container_width=True)
    selected = st.selectbox("Manage account", records, format_func=lambda row: f"{row['name']} · {row['email']}") if records else None
    if selected:
        with st.form("admin_edit_user"):
            name = st.text_input("Name", value=selected["name"])
            email = st.text_input("Email", value=selected["email"])
            role = st.selectbox("Role", ["student", "admin"], index=["student", "admin"].index(selected["role"]))
            save = st.form_submit_button("Save account")
        if save:
            try:
                db.execute("UPDATE users SET name=?,email=?,role=? WHERE id=?", (name.strip(), email.strip().lower(), role, selected["id"]))
                st.success("Account updated.")
                st.rerun()
            except Exception as error:
                st.error(f"Could not update account: {error}")
        col1, col2 = st.columns(2)
        if col1.button("Unblock account" if selected["blocked"] else "Block account", key=f"block_{selected['id']}"):
            db.execute("UPDATE users SET blocked=? WHERE id=?", (0 if selected["blocked"] else 1, selected["id"]))
            st.rerun()
        confirm_delete = col2.checkbox("Confirm permanent deletion", key=f"confirm_user_delete_{selected['id']}")
        if col2.button("Delete account", disabled=not confirm_delete, key=f"delete_user_{selected['id']}"):
            db.execute("DELETE FROM users WHERE id=?", (selected["id"],))
            st.rerun()


def _global_subjects() -> None:
    st.title("Global subjects")
    with st.form("add_global_subject"):
        name = st.text_input("Subject name")
        category = st.text_input("Category", value="General")
        submit = st.form_submit_button("Add global subject", type="primary")
    if submit:
        try:
            db.execute("INSERT INTO global_subjects(name,category) VALUES(?,?)", (name.strip(), category.strip() or "General"))
            st.rerun()
        except Exception as error:
            st.error(f"Could not add subject: {error}")
    for subject in db.query("SELECT * FROM global_subjects ORDER BY category,name"):
        col1, col2, col3, col4 = st.columns([0.35, 0.35, 0.15, 0.15])
        new_name = col1.text_input("Name", subject["name"], key=f"global_name_{subject['id']}")
        new_category = col2.text_input("Category", subject["category"], key=f"global_category_{subject['id']}")
        if col3.button("Save", key=f"global_save_{subject['id']}"):
            try:
                db.execute("UPDATE global_subjects SET name=?,category=? WHERE id=?", (new_name.strip(), new_category.strip(), subject["id"]))
                st.rerun()
            except Exception as error:
                st.error(f"Could not update subject: {error}")
        if col4.button("Delete", key=f"global_delete_{subject['id']}"):
            db.execute("DELETE FROM global_subjects WHERE id=?", (subject["id"],))
            st.rerun()


def _ai_management() -> None:
    st.title("AI management")
    st.caption("Adjust the recommendation weights. They are applied to subject priority and urgency scoring.")
    current = {row["key"]: row["value"] for row in db.query("SELECT * FROM ai_settings")}
    with st.form("ai_weights"):
        urgency = st.slider("Exam urgency weight", 0.0, 1.0, float(current.get("urgency_weight", 0.55)), 0.05)
        difficulty = st.slider("Subject difficulty weight", 0.0, 1.0, float(current.get("difficulty_weight", 0.25)), 0.05)
        priority = st.slider("Study priority weight", 0.0, 1.0, float(current.get("priority_weight", 0.20)), 0.05)
        submit = st.form_submit_button("Save recommendation weights", type="primary")
    if submit:
        for key, value in [("urgency_weight", urgency), ("difficulty_weight", difficulty), ("priority_weight", priority)]:
            db.execute("INSERT OR REPLACE INTO ai_settings(key,value) VALUES(?,?)", (key, value))
        st.success("Recommendation settings saved.")
    counts = db.query(
        """SELECT (SELECT COUNT(*) FROM plans) AS plans,
                  (SELECT COUNT(*) FROM study_logs) AS logs,
                  (SELECT COUNT(*) FROM quizzes) AS quizzes"""
    )[0]
    st.subheader("AI feature activity")
    cols = st.columns(3)
    for column, label in zip(cols, ["Plans generated", "Study records analyzed", "Quiz scores analyzed"]):
        key = {"Plans generated": "plans", "Study records analyzed": "logs", "Quiz scores analyzed": "quizzes"}[label]
        column.metric(label, counts[key])


def _notifications() -> None:
    st.title("Notifications")
    with st.form("broadcast"):
        title = st.text_input("Announcement title")
        message = st.text_area("Message")
        kind = st.selectbox("Type", ["Announcement", "Exam reminder", "Motivation"])
        target = st.selectbox("Audience", ["Everyone", "Students"])
        submit = st.form_submit_button("Send announcement", type="primary")
    if submit:
        if not title.strip() or not message.strip():
            st.error("Add both a title and message.")
        else:
            recipients = db.query("SELECT id FROM users" + (" WHERE role='student'" if target == "Students" else ""))
            for user in recipients:
                db.execute("INSERT INTO notifications(user_id,title,message,kind) VALUES(?,?,?,?)", (user["id"], title.strip(), message.strip(), kind))
            st.success(f"Sent to {len(recipients)} accounts.")
    sent = db.query("SELECT title,message,kind,created_at FROM notifications ORDER BY created_at DESC LIMIT 20")
    if sent:
        st.dataframe(pd.DataFrame(sent).rename(columns={"title": "Title", "message": "Message", "kind": "Type", "created_at": "Sent"}), hide_index=True, use_container_width=True)


def _reports() -> None:
    st.title("Reports")
    logs = db.query(
        """SELECT u.name AS student,s.name AS subject,l.studied_on,l.hours,l.topics_completed,l.focus_score
           FROM study_logs l JOIN users u ON u.id=l.user_id
           LEFT JOIN subjects s ON s.id=l.subject_id ORDER BY l.studied_on DESC"""
    )
    quizzes = db.query(
        """SELECT s.name AS subject,AVG(q.score) AS average_score,COUNT(*) AS attempts
           FROM quizzes q JOIN subjects s ON s.id=q.subject_id GROUP BY s.name ORDER BY average_score"""
    )
    if not logs:
        st.info("Reports will appear as students log study sessions.")
        return
    frame = pd.DataFrame(logs)
    frame["studied_on"] = pd.to_datetime(frame["studied_on"])
    by_week = frame.assign(week=frame["studied_on"].dt.to_period("W").astype(str)).groupby("week", as_index=False)["hours"].sum()
    fig = px.bar(by_week, x="week", y="hours", title="Study hours by week", labels={"week": "Week", "hours": "Hours"})
    fig.update_layout(plot_bgcolor="white", paper_bgcolor="white", margin=dict(l=12, r=12, t=48, b=12))
    st.plotly_chart(fig, use_container_width=True)
    st.subheader("Lowest quiz averages")
    if quizzes:
        st.dataframe(pd.DataFrame(quizzes).rename(columns={"subject": "Subject", "average_score": "Average score", "attempts": "Attempts"}), hide_index=True, use_container_width=True)
    csv = frame.to_csv(index=False).encode("utf-8")
    st.download_button("Download activity CSV", csv, "study-activity.csv", "text/csv")
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import letter
        from reportlab.platypus import SimpleDocTemplate, Spacer, Table, TableStyle, Paragraph
        from reportlab.lib.styles import getSampleStyleSheet

        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter)
        rows = [["Student", "Subject", "Date", "Hours"]] + [
            [str(row.student), str(row.subject or "General"), row.studied_on.strftime("%Y-%m-%d"), f"{row.hours:.1f}"]
            for row in frame.head(40).itertuples()
        ]
        table = Table(rows, repeatRows=1)
        table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#5666d8")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#dce1ec")), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f5f6fb")])]))
        doc.build([Paragraph("Study activity report", getSampleStyleSheet()["Title"]), Spacer(1, 14), table])
        st.download_button("Download activity PDF", buffer.getvalue(), "study-activity.pdf", "application/pdf")
    except ImportError:
        st.caption("Install reportlab to enable PDF reports.")


def _feedback() -> None:
    st.title("Student feedback")
    entries = db.query(
        """SELECT f.*,u.name,u.email FROM feedback f JOIN users u ON f.user_id=u.id
           ORDER BY f.resolved,f.created_at DESC"""
    )
    if not entries:
        st.caption("There is no feedback yet.")
    for item in entries:
        with st.expander(f"{item['name']} · {item['created_at']} · {'Resolved' if item['resolved'] else 'Open'}"):
            st.write(item["message"])
            if item["reply"]:
                st.info(f"Reply sent: {item['reply']}")
            with st.form(f"reply_{item['id']}"):
                reply = st.text_area("Reply", value=item["reply"] or "")
                resolved = st.checkbox("Mark as resolved", value=bool(item["resolved"]))
                submit = st.form_submit_button("Save response")
            if submit:
                db.execute("UPDATE feedback SET reply=?,resolved=? WHERE id=?", (reply.strip() or None, int(resolved), item["id"]))
                st.rerun()


def render_admin_panel(user: dict) -> None:
    pages = {
        "Dashboard": _admin_dashboard,
        "User management": _users,
        "Global subjects": _global_subjects,
        "AI management": _ai_management,
        "Notifications": _notifications,
        "Reports": _reports,
        "Feedback": _feedback,
    }
    with st.sidebar:
        page = st.radio("Admin pages", list(pages), key="admin_page")
    pages[page]()

