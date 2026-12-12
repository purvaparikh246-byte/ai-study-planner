"""SQLite persistence and seed data for the AI Study Planner."""

from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any


DB_PATH = Path(os.environ.get("STUDY_PLANNER_DB", Path(__file__).with_name("study_planner.db")))


def _connect() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _password_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 240_000)
    return f"{salt.hex()}:{digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt_hex, digest_hex = stored_hash.split(":", 1)
        candidate = _password_hash(password, bytes.fromhex(salt_hex)).split(":", 1)[1]
        return secrets.compare_digest(candidate, digest_hex)
    except (ValueError, TypeError):
        return False


def init_db(admin_email: str | None = None, admin_password: str | None = None) -> None:
    """Create the schema, seed sample data, and optionally bootstrap an admin."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _connect() as con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'student' CHECK(role IN ('student', 'admin')),
                blocked INTEGER NOT NULL DEFAULT 0,
                dark_mode INTEGER NOT NULL DEFAULT 0,
                notifications_enabled INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS subjects (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'General',
                priority TEXT NOT NULL DEFAULT 'Medium',
                difficulty INTEGER NOT NULL DEFAULT 3 CHECK(difficulty BETWEEN 1 AND 5),
                target_hours REAL NOT NULL DEFAULT 5,
                exam_date TEXT
            );
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                subject_id INTEGER REFERENCES subjects(id) ON DELETE SET NULL,
                title TEXT NOT NULL,
                task_type TEXT NOT NULL DEFAULT 'Homework',
                due_date TEXT NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS study_logs (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                subject_id INTEGER REFERENCES subjects(id) ON DELETE SET NULL,
                studied_on TEXT NOT NULL,
                hours REAL NOT NULL DEFAULT 0,
                topics_completed INTEGER NOT NULL DEFAULT 0,
                focus_score INTEGER NOT NULL DEFAULT 4
            );
            CREATE TABLE IF NOT EXISTS quizzes (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
                score REAL NOT NULL,
                taken_on TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS plans (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                subject_id INTEGER REFERENCES subjects(id) ON DELETE SET NULL,
                study_date TEXT NOT NULL,
                start_time TEXT NOT NULL,
                duration_hours REAL NOT NULL,
                topic TEXT NOT NULL DEFAULT 'Focused study'
            );
            CREATE TABLE IF NOT EXISTS holidays (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                holiday_date TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                subject_id INTEGER REFERENCES subjects(id) ON DELETE SET NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY,
                user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'Reminder',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                message TEXT NOT NULL,
                reply TEXT,
                resolved INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS global_subjects (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                category TEXT NOT NULL DEFAULT 'General'
            );
            CREATE TABLE IF NOT EXISTS ai_settings (
                key TEXT PRIMARY KEY,
                value REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS password_resets (
                email TEXT PRIMARY KEY COLLATE NOCASE,
                token_hash TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );
            """
        )
        if con.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            _seed(con)
        if admin_email and admin_password:
            existing = con.execute(
                "SELECT role FROM users WHERE email = ? COLLATE NOCASE",
                (admin_email.strip(),),
            ).fetchone()
            if existing is None:
                con.execute(
                    "INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,'admin')",
                    ("Workspace Admin", admin_email.strip().lower(), _password_hash(admin_password)),
                )
            elif existing["role"] != "admin":
                raise ValueError("The configured bootstrap admin email belongs to a non-admin account.")


def _seed(con: sqlite3.Connection) -> None:
    con.execute(
        "INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,?)",
        ("Alex Morgan", "student@example.com", _password_hash("study123"), "student"),
    )
    student_id = con.execute(
        "SELECT id FROM users WHERE email = ?", ("student@example.com",)
    ).fetchone()[0]
    con.execute(
        "INSERT INTO global_subjects(name,category) VALUES (?,?)",
        ("Mathematics", "STEM"),
    )
    for name, category in [
        ("Physics", "STEM"),
        ("Biology", "STEM"),
        ("World History", "Humanities"),
        ("English Literature", "Humanities"),
    ]:
        con.execute(
            "INSERT INTO global_subjects(name,category) VALUES (?,?)",
            (name, category),
        )
    exam_dates = [date.today() + timedelta(days=n) for n in (18, 27, 35, 44)]
    subjects = [
        ("Mathematics", "STEM", "High", 5, 7.0, exam_dates[0]),
        ("Physics", "STEM", "High", 4, 6.0, exam_dates[1]),
        ("Biology", "STEM", "Medium", 3, 5.0, exam_dates[2]),
        ("World History", "Humanities", "Low", 2, 4.0, exam_dates[3]),
    ]
    subject_ids: list[int] = []
    for name, category, priority, difficulty, target, exam in subjects:
        cursor = con.execute(
            """INSERT INTO subjects(user_id,name,category,priority,difficulty,target_hours,exam_date)
               VALUES(?,?,?,?,?,?,?)""",
            (student_id, name, category, priority, difficulty, target, exam.isoformat()),
        )
        subject_ids.append(cursor.lastrowid)

    today = date.today()
    task_rows = [
        (subject_ids[0], "Problem set 6", "Homework", today + timedelta(days=2), 0),
        (subject_ids[1], "Lab report: motion", "Assignment", today + timedelta(days=4), 0),
        (subject_ids[2], "Cell biology project", "Project", today + timedelta(days=8), 0),
        (subject_ids[3], "Read chapter 4", "Homework", today - timedelta(days=1), 1),
        (subject_ids[0], "Revision quiz", "Assignment", today + timedelta(days=6), 0),
    ]
    con.executemany(
        """INSERT INTO tasks(user_id,subject_id,title,task_type,due_date,completed)
           VALUES(?,?,?,?,?,?)""",
        [(student_id, sid, title, kind, due.isoformat(), done) for sid, title, kind, due, done in task_rows],
    )

    for index in range(30):
        studied_on = today - timedelta(days=29 - index)
        for offset, sid in enumerate(subject_ids):
            hours = ((index + offset * 3) % 4) * 0.35
            if hours:
                con.execute(
                    """INSERT INTO study_logs(user_id,subject_id,studied_on,hours,topics_completed,focus_score)
                       VALUES(?,?,?,?,?,?)""",
                    (student_id, sid, studied_on.isoformat(), round(hours, 1), int(hours > 0.7), 3 + (index + offset) % 3),
                )
    for sid, scores in zip(subject_ids, ([58, 64, 61], [72, 68, 75], [84, 79, 88], [91, 87, 94])):
        con.executemany(
            "INSERT INTO quizzes(user_id,subject_id,score,taken_on) VALUES(?,?,?,?)",
            [(student_id, sid, score, (today - timedelta(days=14 - i * 5)).isoformat()) for i, score in enumerate(scores)],
        )
    con.execute(
        "INSERT INTO notifications(user_id,title,message,kind) VALUES(?,?,?,?)",
        (student_id, "A fresh week, a fresh start", "Choose one important topic and give it your full focus today.", "Motivation"),
    )
    con.execute(
        "INSERT INTO holidays(user_id,title,holiday_date) VALUES(?,?,?)",
        (student_id, "Rest & reset day", (today + timedelta(days=12)).isoformat()),
    )
    con.execute("INSERT INTO ai_settings(key,value) VALUES ('urgency_weight',0.55),('difficulty_weight',0.25),('priority_weight',0.20)")


def query(sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    with _connect() as con:
        return [dict(row) for row in con.execute(sql, params).fetchall()]


def execute(sql: str, params: tuple[Any, ...] = ()) -> int:
    with _connect() as con:
        cursor = con.execute(sql, params)
        return cursor.lastrowid


def authenticate(email: str, password: str) -> dict[str, Any] | None:
    users = query("SELECT * FROM users WHERE email = ?", (email.strip(),))
    if not users or users[0]["blocked"] or not verify_password(password, users[0]["password_hash"]):
        return None
    user = users[0]
    return {key: user[key] for key in ("id", "name", "email", "role", "dark_mode", "notifications_enabled")}


def register_user(name: str, email: str, password: str) -> int:
    return execute(
        "INSERT INTO users(name,email,password_hash) VALUES(?,?,?)",
        (name.strip(), email.strip().lower(), _password_hash(password)),
    )


def update_password(user_id: int, password: str) -> None:
    execute("UPDATE users SET password_hash=? WHERE id=?", (_password_hash(password), user_id))


def set_reset_token(email: str, token: str) -> None:
    execute(
        """INSERT OR REPLACE INTO password_resets(email,token_hash,expires_at)
           VALUES(?,?,?)""",
        (email.strip().lower(), hashlib.sha256(token.encode()).hexdigest(), (datetime.now() + timedelta(minutes=15)).isoformat()),
    )


def consume_reset_token(email: str, token: str) -> bool:
    with _connect() as con:
        row = con.execute("SELECT token_hash,expires_at FROM password_resets WHERE email=?", (email.strip().lower(),)).fetchone()
        if not row:
            return False
        valid = (
            datetime.fromisoformat(row["expires_at"]) > datetime.now()
            and secrets.compare_digest(row["token_hash"], hashlib.sha256(token.encode()).hexdigest())
        )
        if valid:
            con.execute("DELETE FROM password_resets WHERE email=?", (email.strip().lower(),))
        return valid


def update_profile(user_id: int, name: str, email: str, dark_mode: bool, notifications_enabled: bool) -> None:
    execute(
        "UPDATE users SET name=?,email=?,dark_mode=?,notifications_enabled=? WHERE id=?",
        (name.strip(), email.strip().lower(), int(dark_mode), int(notifications_enabled), user_id),
    )


def get_subjects(user_id: int) -> list[dict[str, Any]]:
    return query("SELECT * FROM subjects WHERE user_id=? ORDER BY name", (user_id,))


def create_study_log(user_id: int, subject_id: int | None, hours: float, topics: int = 0, focus: int = 4) -> None:
    execute(
        "INSERT INTO study_logs(user_id,subject_id,studied_on,hours,topics_completed,focus_score) VALUES(?,?,?,?,?,?)",
        (user_id, subject_id, date.today().isoformat(), hours, topics, focus),
    )


def create_plan(user_id: int, sessions: list[dict[str, Any]]) -> None:
    with _connect() as con:
        con.execute("DELETE FROM plans WHERE user_id=? AND study_date>=?", (user_id, date.today().isoformat()))
        con.executemany(
            """INSERT INTO plans(user_id,subject_id,study_date,start_time,duration_hours,topic)
               VALUES(?,?,?,?,?,?)""",
            [
                (user_id, s["subject_id"], s["study_date"], s["start_time"], s["duration_hours"], s["topic"])
                for s in sessions
            ],
        )

