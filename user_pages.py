"""Student-facing pages for Studyflow."""

from __future__ import annotations

import calendar as calendar_module
import re
import time
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

import database as db
import ml_engine


COLORS = ["#6674dd", "#67b89a", "#f0b968", "#8d9ab3", "#d9899d"]


def _subjects(user_id: int) -> list[dict[str, Any]]:
    return db.get_subjects(user_id)


def _subject_options(subjects: list[dict[str, Any]]) -> dict[str, int]:
    return {s["name"]: s["id"] for s in subjects}


def _title(title: str, subtitle: str = "") -> None:
    st.markdown("<div class='eyebrow'>YOUR STUDY SPACE</div>", unsafe_allow_html=True)
    st.title(title)
    if subtitle:
        st.markdown(f"<div class='muted'>{subtitle}</div>", unsafe_allow_html=True)


def _kpis(items: list[tuple[str, Any, str]]) -> None:
    columns = st.columns(len(items))
    for column, (label, value, delta) in zip(columns, items):
        column.metric(label, value, delta)


def _dashboard(user: dict[str, Any]) -> None:
    today = date.today()
    logs = db.query("SELECT * FROM study_logs WHERE user_id=? ORDER BY studied_on", (user["id"],))
    subjects = _subjects(user["id"])
    tasks = db.query("SELECT * FROM tasks WHERE user_id=? AND completed=0", (user["id"],))
    plans = db.query(
        """SELECT p.*,s.name AS subject FROM plans p LEFT JOIN subjects s ON p.subject_id=s.id
           WHERE p.user_id=? AND p.study_date=? ORDER BY p.start_time""",
        (user["id"], today.isoformat()),
    )
    scheduled_hours = sum(float(p["duration_hours"]) for p in plans)
    study_days = sorted({row["studied_on"] for row in logs if float(row["hours"]) > 0}, reverse=True)
    streak = 0
    study_day_set = {date.fromisoformat(day) for day in study_days}
    expected_day = today if today in study_day_set else today - timedelta(days=1)
    for studied_day in sorted(study_day_set, reverse=True):
        if studied_day != expected_day:
            break
        streak += 1
        expected_day -= timedelta(days=1)
    exams = [s for s in subjects if s.get("exam_date") and s["exam_date"] >= today.isoformat()]
    nearest = min(exams, key=lambda s: s["exam_date"]) if exams else None
    days_left = (date.fromisoformat(nearest["exam_date"]) - today).days if nearest else None
    quotes = [
        "Small steps each day become remarkable progress.",
        "Focus on the next page, not the whole book.",
        "Consistency is a quiet kind of confidence.",
        "You don't need perfect focus. Just begin.",
    ]
    quote = quotes[today.toordinal() % len(quotes)]
    _title(f"Good to see you, {user['name'].split()[0]}.", "A calm plan makes space for meaningful progress.")
    st.info(f"“{quote}”")
    _kpis(
        [
            ("Study streak", f"{streak} days", "Keep showing up"),
            ("Today's study time", f"{scheduled_hours:.1f}h", f"{len(plans)} planned sessions"),
            ("Pending tasks", len(tasks), "Ready when you are"),
            ("Next exam", f"{days_left} days" if days_left is not None else "Not set", nearest["name"] if nearest else "Add an exam date"),
        ]
    )
    st.subheader("Today's rhythm")
    if plans:
        for plan in plans:
            st.markdown(f"**{plan['start_time']}**　 ·　 {plan['subject'] or 'Study session'}　 ·　 {plan['topic']}　 ·　 {plan['duration_hours']:g}h")
    else:
        st.caption("Nothing planned for today yet. Your AI planner can create a gentle weekly rhythm.")
    soon = db.query(
        """SELECT t.title,t.due_date,s.name AS subject FROM tasks t LEFT JOIN subjects s ON s.id=t.subject_id
           WHERE t.user_id=? AND t.completed=0 AND t.due_date>=? ORDER BY t.due_date LIMIT 4""",
        (user["id"], today.isoformat()),
    )
    if soon:
        st.subheader("Coming up")
        for task in soon:
            st.markdown(f"• **{task['title']}** · {task['subject'] or 'General'} · due {task['due_date']}")


def _subject_management(user: dict[str, Any]) -> None:
    _title("Your subjects", "Shape your study list around the semester you actually have.")
    subjects = _subjects(user["id"])
    with st.expander("＋ Add a subject", expanded=not subjects):
        with st.form("add_subject"):
            name = st.text_input("Subject name")
            category = st.text_input("Category", value="General")
            priority = st.selectbox("Priority", ["High", "Medium", "Low"])
            difficulty = st.slider("Difficulty", 1, 5, 3)
            target = st.number_input("Weekly target (hours)", 1.0, 40.0, 5.0, 0.5)
            exam = st.date_input("Exam date (optional)", value=None)
            submit = st.form_submit_button("Add subject", type="primary")
        if submit:
            if not name.strip():
                st.error("Give your subject a name.")
            else:
                try:
                    db.execute(
                        """INSERT INTO subjects(user_id,name,category,priority,difficulty,target_hours,exam_date)
                           VALUES(?,?,?,?,?,?,?)""",
                        (user["id"], name.strip(), category.strip() or "General", priority, difficulty, target, exam.isoformat() if exam else None),
                    )
                    st.rerun()
                except Exception as error:
                    st.error(f"Could not add subject: {error}")
    if not subjects:
        st.caption("Your subjects will appear here.")
        return
    for subject in subjects:
        with st.expander(f"{subject['name']}  ·  {subject['priority']} priority"):
            with st.form(f"edit_subject_{subject['id']}"):
                name = st.text_input("Name", value=subject["name"])
                category = st.text_input("Category", value=subject["category"])
                priority = st.selectbox("Priority", ["High", "Medium", "Low"], index=["High", "Medium", "Low"].index(subject["priority"]))
                difficulty = st.slider("Difficulty", 1, 5, int(subject["difficulty"]), key=f"difficulty_{subject['id']}")
                target = st.number_input("Weekly target (hours)", 1.0, 40.0, float(subject["target_hours"]), 0.5, key=f"target_{subject['id']}")
                current_exam = date.fromisoformat(subject["exam_date"]) if subject["exam_date"] else None
                exam = st.date_input("Exam date", value=current_exam, key=f"exam_{subject['id']}")
                save, delete = st.columns(2)
                submitted = save.form_submit_button("Save changes")
                deleted = delete.form_submit_button("Delete subject")
            if submitted:
                db.execute(
                    """UPDATE subjects SET name=?,category=?,priority=?,difficulty=?,target_hours=?,exam_date=?
                       WHERE id=? AND user_id=?""",
                    (name.strip(), category.strip() or "General", priority, difficulty, target, exam.isoformat() if exam else None, subject["id"], user["id"]),
                )
                st.rerun()
            if deleted:
                db.execute("DELETE FROM subjects WHERE id=? AND user_id=?", (subject["id"], user["id"]))
                st.rerun()


def _planner(user: dict[str, Any]) -> None:
    _title("AI study planner", "A realistic weekly timetable shaped by deadlines, difficulty, and priorities.")
    subjects = _subjects(user["id"])
    if not subjects:
        st.warning("Add at least one subject before generating a plan.")
        return
    options = _subject_options(subjects)
    labels = st.multiselect("Subjects to include", list(options), default=list(options))
    hours = st.slider("Available study time each day", 1.0, 8.0, 3.0, 0.5)
    recommendation = ml_engine.recommend_subjects(
        subjects,
        db.query("SELECT * FROM study_logs WHERE user_id=?", (user["id"],)),
        db.query("SELECT q.*,s.name AS subject FROM quizzes q JOIN subjects s ON s.id=q.subject_id WHERE q.user_id=?", (user["id"],)),
        {row["key"]: row["value"] for row in db.query("SELECT * FROM ai_settings")},
    )
    if not recommendation.empty:
        st.caption(f"Suggested next subject: **{recommendation.iloc[0]['subject']}** · {recommendation.iloc[0]['reason']}")
    if st.button("Regenerate plan", type="primary"):
        ids = [options[label] for label in labels]
        if not ids:
            st.warning("Choose at least one subject for your plan.")
            return
        sessions = ml_engine.make_weekly_plan(subjects, hours, ids)
        db.create_plan(user["id"], sessions)
        st.success(f"Created {len(sessions)} focused sessions for the next seven days.")
    plans = db.query(
        """SELECT p.*,s.name AS subject FROM plans p LEFT JOIN subjects s ON s.id=p.subject_id
           WHERE p.user_id=? AND p.study_date>=? ORDER BY p.study_date,p.start_time""",
        (user["id"], date.today().isoformat()),
    )
    if plans:
        frame = pd.DataFrame(plans)
        frame["Day"] = pd.to_datetime(frame["study_date"]).dt.strftime("%a, %b %d")
        st.dataframe(frame[["Day", "start_time", "subject", "topic", "duration_hours"]].rename(columns={"start_time": "Start", "subject": "Subject", "topic": "Focus", "duration_hours": "Hours"}), hide_index=True, use_container_width=True)


def _tasks(user: dict[str, Any]) -> None:
    _title("Task manager", "Keep assignments, projects, and homework moving forward.")
    subjects = _subjects(user["id"])
    choices = {"No subject": None, **_subject_options(subjects)}
    with st.expander("＋ Add a task", expanded=False):
        with st.form("add_task"):
            title = st.text_input("Task")
            kind = st.selectbox("Type", ["Assignment", "Project", "Homework"])
            due = st.date_input("Due date", value=date.today() + timedelta(days=7))
            subject_label = st.selectbox("Subject", list(choices))
            submit = st.form_submit_button("Add task", type="primary")
        if submit:
            if title.strip():
                db.execute(
                    "INSERT INTO tasks(user_id,subject_id,title,task_type,due_date) VALUES(?,?,?,?,?)",
                    (user["id"], choices[subject_label], title.strip(), kind, due.isoformat()),
                )
                st.rerun()
            st.error("Enter a task title.")
    tasks = db.query(
        """SELECT t.*,s.name AS subject FROM tasks t LEFT JOIN subjects s ON s.id=t.subject_id
           WHERE t.user_id=? ORDER BY t.completed,t.due_date""",
        (user["id"],),
    )
    if not tasks:
        st.caption("No tasks yet. Add one when you're ready.")
    for task in tasks:
        col1, col2, col3, col4 = st.columns([0.08, 0.52, 0.22, 0.12])
        done = col1.checkbox("Complete", value=bool(task["completed"]), key=f"task_done_{task['id']}", label_visibility="collapsed")
        if done != bool(task["completed"]):
            db.execute("UPDATE tasks SET completed=? WHERE id=? AND user_id=?", (int(done), task["id"], user["id"]))
            st.rerun()
        col2.markdown(f"~~{task['title']}~~" if task["completed"] else f"**{task['title']}**")
        col3.caption(f"{task['subject'] or 'General'} · {task['task_type']}")
        col4.caption(f"Due {task['due_date']}")


def _calendar(user: dict[str, Any]) -> None:
    _title("Calendar", "A clear view of exams, deadlines, and study sessions.")
    today = date.today()
    with st.expander("＋ Add a holiday or personal day"):
        with st.form("add_holiday"):
            holiday_title = st.text_input("Holiday name", placeholder="Reading week")
            holiday_date = st.date_input("Date", value=today + timedelta(days=7))
            submitted = st.form_submit_button("Add to calendar")
        if submitted:
            if holiday_title.strip():
                db.execute(
                    "INSERT INTO holidays(user_id,title,holiday_date) VALUES(?,?,?)",
                    (user["id"], holiday_title.strip(), holiday_date.isoformat()),
                )
                st.rerun()
            st.error("Enter a name for this day.")
    year = st.selectbox("Year", [today.year - 1, today.year, today.year + 1], index=1)
    month = st.selectbox("Month", list(range(1, 13)), index=today.month - 1, format_func=lambda value: calendar_module.month_name[value])
    weeks = calendar_module.monthcalendar(year, month)
    events: dict[int, list[str]] = {}
    for subject in _subjects(user["id"]):
        if subject["exam_date"] and subject["exam_date"][:7] == f"{year:04d}-{month:02d}":
            exam = date.fromisoformat(subject["exam_date"])
            events.setdefault(exam.day, []).append(f"📘 {subject['name']} exam")
    tasks = db.query("SELECT title,due_date FROM tasks WHERE user_id=? AND completed=0", (user["id"],))
    for task in tasks:
        if task["due_date"][:7] == f"{year:04d}-{month:02d}":
            due = date.fromisoformat(task["due_date"])
            events.setdefault(due.day, []).append(f"◦ {task['title']}")
    holidays = db.query(
        "SELECT id,title,holiday_date FROM holidays WHERE user_id=? AND holiday_date LIKE ?",
        (user["id"], f"{year:04d}-{month:02d}-%"),
    )
    for holiday in holidays:
        holiday_day = date.fromisoformat(holiday["holiday_date"])
        events.setdefault(holiday_day.day, []).append(f"🌿 {holiday['title']}")
    st.markdown(f"### {calendar_module.month_name[month]} {year}")
    columns = st.columns(7)
    for column, weekday in zip(columns, ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]):
        column.markdown(f"**{weekday}**")
    for week in weeks:
        columns = st.columns(7)
        for column, day_number in zip(columns, week):
            if day_number == 0:
                column.write(" ")
            else:
                marker = " ·" if day_number in events else ""
                column.markdown(f"**{day_number}{marker}**")
                for event in events.get(day_number, []):
                    column.caption(event)
    if holidays:
        with st.expander("Manage holidays this month"):
            for holiday in holidays:
                col1, col2 = st.columns([0.75, 0.25])
                col1.caption(f"{holiday['holiday_date']} · {holiday['title']}")
                if col2.button("Remove", key=f"remove_holiday_{holiday['id']}"):
                    db.execute("DELETE FROM holidays WHERE id=? AND user_id=?", (holiday["id"], user["id"]))
                    st.rerun()


@st.fragment(run_every="1s")
def _timer_display(user_id: int) -> None:
    end_at = st.session_state.get("pomodoro_end")
    phase = st.session_state.get("pomodoro_phase", "idle")
    if not end_at:
        st.caption("Your timer is ready whenever you are.")
        return
    remaining = max(0, int(end_at - time.time()))
    if remaining == 0 and phase == "focus":
        if not st.session_state.get("pomodoro_logged"):
            minutes = int(st.session_state.get("pomodoro_minutes", 25))
            subject_id = st.session_state.get("pomodoro_subject")
            db.create_study_log(user_id, subject_id, round(minutes / 60, 2), 0, 4)
            st.session_state.pomodoro_logged = True
        st.session_state.pomodoro_phase = "break"
        st.session_state.pomodoro_end = time.time() + int(st.session_state.get("pomodoro_break_minutes", 5)) * 60
        phase = "break"
        remaining = int(st.session_state.get("pomodoro_break_minutes", 5)) * 60
        st.success("Focus session complete. Your study time has been logged.")
    elif remaining == 0 and phase == "break":
        st.session_state.pomodoro_end = None
        st.session_state.pomodoro_phase = "idle"
        st.success("Break complete. You're ready for another focused session.")
        return
    label = "Break" if phase == "break" else "Focus session"
    st.subheader(f"{label} · {remaining // 60:02d}:{remaining % 60:02d}")
    if st.button("Finish break" if phase == "break" else "End session", key="timer_stop"):
        if phase == "focus" and not st.session_state.get("pomodoro_logged"):
            elapsed = max(0, int(st.session_state.get("pomodoro_minutes", 25) * 60 - remaining))
            if elapsed >= 60:
                db.create_study_log(user_id, st.session_state.get("pomodoro_subject"), round(elapsed / 3600, 2), 0, 4)
        st.session_state.pomodoro_end = None
        st.session_state.pomodoro_phase = "idle"
        st.session_state.pomodoro_logged = False
        st.rerun()


def _pomodoro(user: dict[str, Any]) -> None:
    _title("Pomodoro", "Protect your attention with a gentle focus-and-rest rhythm.")
    subjects = _subjects(user["id"])
    labels = ["General focus"] + [s["name"] for s in subjects]
    ids = {s["name"]: s["id"] for s in subjects}
    duration = st.radio("Focus session", [25, 50], horizontal=True, format_func=lambda n: f"{n} minutes")
    subject_label = st.selectbox("Focus subject", labels)
    interval, break_length = ml_engine.suggest_breaks(duration)
    st.caption(f"A {break_length}-minute break follows each completed focus block.")
    if st.button("Start focus session", type="primary", disabled=bool(st.session_state.get("pomodoro_end"))):
        st.session_state.pomodoro_end = time.time() + duration * 60
        st.session_state.pomodoro_phase = "focus"
        st.session_state.pomodoro_minutes = duration
        st.session_state.pomodoro_subject = ids.get(subject_label)
        st.session_state.pomodoro_break_minutes = break_length
        st.session_state.pomodoro_logged = False
    _timer_display(user["id"])


def _progress(user: dict[str, Any]) -> None:
    _title("Progress tracker", "See the steady effort behind your goals.")
    logs = db.query("SELECT * FROM study_logs WHERE user_id=? ORDER BY studied_on", (user["id"],))
    subjects = _subjects(user["id"])
    quizzes = db.query(
        """SELECT q.score,q.taken_on,s.id AS subject_id,s.name AS subject
           FROM quizzes q JOIN subjects s ON q.subject_id=s.id WHERE q.user_id=?""",
        (user["id"],),
    )
    if not logs:
        st.info("Log a study session to start seeing your progress.")
        return
    frame = pd.DataFrame(logs)
    frame["studied_on"] = pd.to_datetime(frame["studied_on"])
    total_hours = float(frame["hours"].sum())
    topics = int(frame["topics_completed"].sum())
    task_counts = db.query(
        "SELECT COUNT(*) AS total,SUM(completed) AS completed FROM tasks WHERE user_id=?",
        (user["id"],),
    )[0]
    completion = (100 * int(task_counts["completed"] or 0) / task_counts["total"]) if task_counts["total"] else 0
    target_weekly = sum(float(s["target_hours"]) for s in subjects)
    recent = frame[frame["studied_on"] >= pd.Timestamp(date.today() - timedelta(days=6))]["hours"].sum()
    _kpis([("Hours studied", f"{total_hours:.1f}", "All logged sessions"), ("Topics completed", topics, "Keep building"), ("This week", f"{recent:.1f}h", f"of {target_weekly:g}h target"), ("Task completion", f"{completion:.0f}%", f"{task_counts['completed'] or 0} of {task_counts['total']} tasks")])
    st.progress(min(max(completion / 100, 0), 1), text="Overall task completion")
    by_day = frame.groupby("studied_on", as_index=False)["hours"].sum()
    fig = px.line(by_day, x="studied_on", y="hours", markers=True, labels={"studied_on": "Day", "hours": "Study hours"}, title="Daily study rhythm")
    fig.update_traces(line_color=COLORS[0], fill="tozeroy", fillcolor="rgba(102,116,221,.10)")
    fig.update_layout(plot_bgcolor="white", paper_bgcolor="white", margin=dict(l=12, r=12, t=48, b=12), height=310)
    st.plotly_chart(fig, use_container_width=True)
    heatmap_days = pd.date_range(date.today() - timedelta(days=83), date.today(), freq="D")
    heatmap_base = pd.DataFrame({"studied_on": heatmap_days})
    daily_hours = frame.groupby("studied_on", as_index=False)["hours"].sum()
    heatmap_base = heatmap_base.merge(daily_hours, on="studied_on", how="left").fillna({"hours": 0})
    heatmap_base["weekday"] = heatmap_base["studied_on"].dt.day_name().str[:3]
    heatmap_base["week"] = ((heatmap_base["studied_on"] - heatmap_base["studied_on"].min()).dt.days // 7)
    heatmap_pivot = heatmap_base.pivot(index="week", columns="weekday", values="hours").reindex(columns=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]).fillna(0)
    heatmap = px.imshow(
        heatmap_pivot,
        labels={"x": "Day", "y": "Week", "color": "Hours"},
        x=heatmap_pivot.columns,
        y=[f"Week {int(index) + 1}" for index in heatmap_pivot.index],
        color_continuous_scale=["#f1f2fa", "#6674dd"],
        title="Study activity · last 12 weeks",
        aspect="auto",
    )
    heatmap.update_layout(margin=dict(l=12, r=12, t=48, b=12), height=260, coloraxis_colorbar=dict(title="Hours"))
    st.plotly_chart(heatmap, use_container_width=True)
    left, right = st.columns(2)
    with left:
        if subjects:
            by_subject = frame.merge(pd.DataFrame(subjects)[["id", "name"]], left_on="subject_id", right_on="id", how="left")
            subject_hours = by_subject.groupby("name", as_index=False)["hours"].sum()
        else:
            subject_hours = pd.DataFrame(columns=["name", "hours"])
        if not subject_hours.empty:
            donut = px.pie(subject_hours, values="hours", names="name", hole=0.68, title="Hours by subject", color_discrete_sequence=COLORS)
            donut.update_layout(margin=dict(l=8, r=8, t=48, b=8), legend_title_text="")
            st.plotly_chart(donut, use_container_width=True)
    with right:
        if quizzes:
            weak = ml_engine.analyze_weak_subjects(quizzes)
            st.markdown("#### Quiz confidence")
            for _, row in weak.iterrows():
                st.markdown(f"**{row['subject']}** · {row['average_score']:.0f}% · {row['status']}")
                st.progress(min(max(float(row["average_score"]) / 100, 0), 1))
    risk = ml_engine.predict_syllabus_risk(subjects, logs)
    if not risk.empty:
        st.markdown("#### Syllabus check-in")
        st.dataframe(risk.rename(columns={"subject": "Subject", "risk": "Estimate", "probability": "Risk probability"}), hide_index=True, use_container_width=True)
    goals = ml_engine.generate_goals(subjects)
    st.caption(f"Suggested pace: {goals['daily_hours']} hours per day · {goals['weekly_hours']} hours each week.")


def _assistant(user: dict[str, Any]) -> None:
    _title("Study assistant", "A small, private study companion powered by your notes.")
    subjects = _subjects(user["id"])
    labels = ["All subjects"] + [s["name"] for s in subjects]
    label = st.selectbox("Use notes from", labels)
    params: tuple[Any, ...] = (user["id"],)
    sql = "SELECT title,content FROM notes WHERE user_id=?"
    if label != "All subjects":
        subject_id = _subject_options(subjects)[label]
        sql += " AND subject_id=?"
        params = (user["id"], subject_id)
    notes = db.query(sql, params)
    prompt = st.text_area("What would you like help with?", placeholder="Ask a study question, request a summary, or type “quiz me”.")
    if st.button("Get study help", type="primary"):
        if not prompt.strip():
            st.warning("Write a question or request first.")
        else:
            content = " ".join(f"{n['title']}. {n['content']}" for n in notes)
            if re.search(r"\bquiz|practice questions?\b", prompt, re.I):
                sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", content) if len(s.strip()) > 35]
                if sentences:
                    st.markdown("### Quick practice")
                    for index, sentence in enumerate(sentences[:5], start=1):
                        st.markdown(f"{index}. Explain this idea in your own words: **{sentence[:180]}**")
                else:
                    st.info("Add a few notes first and I can turn their key ideas into practice prompts.")
            elif re.search(r"\bsummar|overview|key points\b", prompt, re.I):
                if content:
                    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", content) if s.strip()]
                    st.markdown("### Your notes, at a glance")
                    st.write(" ".join(sentences[:5])[:1200])
                else:
                    st.info("There are no notes to summarize yet.")
            elif content and any(word.lower() in content.lower() for word in re.findall(r"\w+", prompt) if len(word) > 4):
                st.markdown("### A useful place to start")
                st.write("Try retrieving the idea from memory, then compare it with these relevant notes:")
                st.write(content[:1000] + ("…" if len(content) > 1000 else ""))
                st.caption("For a difficult topic, break it into a definition, one worked example, and a teach-back in your own words.")
            else:
                st.markdown("### Let's work through it")
                st.write("Start with what you already know, name the exact step that feels unclear, then test one small example. If you share a topic or add related notes, I can make the practice more specific.")
                st.caption("This assistant works locally from your notes; it does not send questions or files to an external AI service.")


def _notes(user: dict[str, Any]) -> None:
    _title("Notes", "Collect your ideas, reading notes, and revision sheets in one place.")
    subjects = _subjects(user["id"])
    choices = {"General": None, **_subject_options(subjects)}
    with st.expander("＋ Create a note", expanded=False):
        with st.form("create_note"):
            title = st.text_input("Note title")
            subject = st.selectbox("Subject", list(choices))
            content = st.text_area("Markdown content", height=180, placeholder="## Key idea\n\nWrite your notes here…")
            submit = st.form_submit_button("Save note", type="primary")
        if submit:
            if title.strip() and content.strip():
                db.execute("INSERT INTO notes(user_id,subject_id,title,content) VALUES(?,?,?,?)", (user["id"], choices[subject], title.strip(), content.strip()))
                st.rerun()
            st.error("Add a title and some note content.")
    uploaded = st.file_uploader("Import a PDF", type=["pdf"])
    if uploaded is not None and st.button("Extract PDF text"):
        try:
            from pypdf import PdfReader

            from io import BytesIO

            reader = PdfReader(BytesIO(uploaded.getvalue()))
            extracted = "\n\n".join(page.extract_text() or "" for page in reader.pages).strip()
            if not extracted:
                st.warning("This PDF has no extractable text. Scanned pages need OCR first.")
            else:
                db.execute("INSERT INTO notes(user_id,title,content) VALUES(?,?,?)", (user["id"], uploaded.name.rsplit(".", 1)[0], extracted[:50000]))
                st.success("PDF text imported as a general note.")
                st.rerun()
        except Exception as error:
            st.error(f"Could not read the PDF: {error}")
    search = st.text_input("Search notes", placeholder="Search titles and note content")
    notes = db.query(
        """SELECT n.*,s.name AS subject FROM notes n LEFT JOIN subjects s ON n.subject_id=s.id
           WHERE n.user_id=? ORDER BY n.updated_at DESC""",
        (user["id"],),
    )
    if search:
        notes = [n for n in notes if search.casefold() in n["title"].casefold() or search.casefold() in n["content"].casefold()]
    for note in notes:
        with st.expander(f"{note['title']} · {note['subject'] or 'General'}"):
            st.markdown(note["content"])
            if st.button("Delete note", key=f"delete_note_{note['id']}"):
                db.execute("DELETE FROM notes WHERE id=? AND user_id=?", (note["id"], user["id"]))
                st.rerun()
    if not notes:
        st.caption("No matching notes yet.")


def _settings(user: dict[str, Any]) -> None:
    _title("Settings & notifications", "Keep your account comfortable and your reminders useful.")
    profile = db.query("SELECT * FROM users WHERE id=?", (user["id"],))[0]
    with st.form("profile_form"):
        name = st.text_input("Name", value=profile["name"])
        email = st.text_input("Email", value=profile["email"])
        dark = st.toggle("Dark theme", value=bool(profile["dark_mode"]))
        reminders = st.toggle("Study and deadline notifications", value=bool(profile["notifications_enabled"]))
        save = st.form_submit_button("Save profile", type="primary")
    if save:
        try:
            db.update_profile(user["id"], name, email, dark, reminders)
            st.session_state.user.update({"name": name, "email": email, "dark_mode": int(dark), "notifications_enabled": int(reminders)})
            st.success("Your profile is up to date.")
            st.rerun()
        except Exception as error:
            st.error(f"Could not update your profile: {error}")
    with st.form("password_form"):
        st.subheader("Change password")
        old_password = st.text_input("Current password", type="password")
        new_password = st.text_input("New password (at least 8 characters)", type="password")
        change = st.form_submit_button("Update password")
    if change:
        if not db.verify_password(old_password, profile["password_hash"]):
            st.error("Your current password wasn't correct.")
        elif len(new_password) < 8:
            st.error("Use a password with at least 8 characters.")
        else:
            db.update_password(user["id"], new_password)
            st.success("Password updated.")
    st.subheader("Your notifications")
    notifications = db.query("SELECT * FROM notifications WHERE user_id IS NULL OR user_id=? ORDER BY created_at DESC LIMIT 20", (user["id"],))
    pending_tasks = db.query("SELECT title,due_date FROM tasks WHERE user_id=? AND completed=0 AND due_date>=? AND due_date<=? ORDER BY due_date", (user["id"], date.today().isoformat(), (date.today() + timedelta(days=7)).isoformat()))
    upcoming_exams = [s for s in _subjects(user["id"]) if s["exam_date"] and date.today().isoformat() <= s["exam_date"] <= (date.today() + timedelta(days=14)).isoformat()]
    for task in pending_tasks:
        notifications.insert(0, {"title": f"Task due {task['due_date']}", "kind": "Assignment alert", "message": task["title"], "created_at": "Upcoming"})
    for subject in upcoming_exams:
        remaining = (date.fromisoformat(subject["exam_date"]) - date.today()).days
        notifications.insert(0, {"title": f"{subject['name']} exam · {remaining} days", "kind": "Exam countdown", "message": f"Your exam is scheduled for {subject['exam_date']}.", "created_at": "Upcoming"})
    if notifications:
        for notification in notifications:
            st.markdown(f"**{notification['title']}** · {notification['kind']}  \n{notification['message']}  \n<small>{notification['created_at']}</small>", unsafe_allow_html=True)
    else:
        st.caption("Nothing new. You're all caught up.")
    with st.expander("Share feedback"):
        with st.form("feedback_form"):
            message = st.text_area("What could we improve?")
            submit = st.form_submit_button("Send feedback")
        if submit:
            if message.strip():
                db.execute("INSERT INTO feedback(user_id,message) VALUES(?,?)", (user["id"], message.strip()))
                st.success("Thanks for helping make Studyflow better.")
            else:
                st.error("Write a short note before sending.")


def render_user_panel(user: dict[str, Any]) -> None:
    pages = {
        "Dashboard": _dashboard,
        "Subjects": _subject_management,
        "AI Planner": _planner,
        "Tasks": _tasks,
        "Calendar": _calendar,
        "Pomodoro": _pomodoro,
        "Progress": _progress,
        "AI Assistant": _assistant,
        "Notes": _notes,
        "Settings": _settings,
    }
    with st.sidebar:
        page = st.radio("Student pages", list(pages), key="student_page")
    pages[page](user)

