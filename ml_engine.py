"""Small, transparent recommendation models for study planning."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier


def _priority_value(priority: str) -> float:
    return {"High": 1.0, "Medium": 0.65, "Low": 0.35}.get(priority, 0.5)


def predict_syllabus_risk(subjects: list[dict[str, Any]], logs: list[dict[str, Any]]) -> pd.DataFrame:
    """Fit a lightweight classifier and estimate per-subject completion risk."""
    if not subjects:
        return pd.DataFrame(columns=["subject", "risk", "probability"])
    history = pd.DataFrame(logs)
    if history.empty:
        studied = pd.Series(dtype=float)
    else:
        history["studied_on"] = pd.to_datetime(history["studied_on"])
        recent = history[history["studied_on"] >= pd.Timestamp(date.today() - timedelta(days=6))]
        studied = recent.groupby("subject_id")["hours"].sum()
    features: list[list[float]] = []
    labels: list[int] = []
    rng = np.random.default_rng(42)
    for _ in range(600):
        progress_ratio = float(rng.uniform(0, 1.5))
        days = float(rng.integers(0, 91))
        difficulty = float(rng.integers(1, 6))
        priority = float(rng.uniform(0.35, 1))
        risk_threshold = min(1.0, 0.6 + 0.35 * (1 - days / 90) + difficulty * 0.02 + priority * 0.03)
        features.append([progress_ratio, days, difficulty, priority])
        labels.append(int(progress_ratio < risk_threshold))
    model = RandomForestClassifier(n_estimators=80, max_depth=5, random_state=42, class_weight="balanced")
    model.fit(np.asarray(features), np.asarray(labels))

    rows = []
    for subject in subjects:
        total = max(float(subject.get("target_hours", 5)), 1.0)
        progress = float(studied.get(subject["id"], 0))
        try:
            days = max((date.fromisoformat(subject["exam_date"]) - date.today()).days, 0)
        except (ValueError, TypeError):
            days = 30
        priority = _priority_value(subject.get("priority", "Medium"))
        probability = float(model.predict_proba([[progress / total, days, int(subject.get("difficulty", 3)), priority]])[0][1])
        rows.append({"subject": subject["name"], "risk": "At risk" if probability >= 0.5 else "On track", "probability": round(probability, 3)})
    return pd.DataFrame(rows)


def recommend_subjects(
    subjects: list[dict[str, Any]],
    logs: list[dict[str, Any]],
    quizzes: list[dict[str, Any]],
    weights: dict[str, float] | None = None,
) -> pd.DataFrame:
    if not subjects:
        return pd.DataFrame(columns=["subject", "score", "reason"])
    hours_by_id: dict[int, float] = {}
    if logs:
        hours_by_id = pd.DataFrame(logs).groupby("subject_id")["hours"].sum().to_dict()
    quiz_by_id: dict[int, float] = {}
    if quizzes:
        quiz_by_id = pd.DataFrame(quizzes).groupby("subject_id")["score"].mean().to_dict()
    weights = weights or {}
    urgency_weight = float(weights.get("urgency_weight", 0.45))
    priority_weight = float(weights.get("priority_weight", 0.25))
    difficulty_weight = float(weights.get("difficulty_weight", 0.15))
    total_weight = urgency_weight + priority_weight + difficulty_weight
    if total_weight > 1:
        urgency_weight /= total_weight
        priority_weight /= total_weight
        difficulty_weight /= total_weight
    remaining_weight = max(0.0, 1.0 - urgency_weight - priority_weight - difficulty_weight)
    rows = []
    for subject in subjects:
        try:
            days = max((date.fromisoformat(subject["exam_date"]) - date.today()).days, 1)
        except (ValueError, TypeError):
            days = 30
        urgency = 1 / days
        progress_gap = 1 / (1 + float(hours_by_id.get(subject["id"], 0)) / max(subject["target_hours"], 1))
        quiz_gap = 1 - float(quiz_by_id.get(subject["id"], 75)) / 100
        score = 100 * (
            urgency_weight * min(urgency * 10, 1)
            + priority_weight * _priority_value(subject["priority"])
            + difficulty_weight * int(subject["difficulty"]) / 5
            + remaining_weight * (0.65 * progress_gap + 0.35 * quiz_gap)
        )
        rows.append({"subject": subject["name"], "score": round(score, 1), "reason": f"{days} days to exam · {subject['priority'].lower()} priority"})
    return pd.DataFrame(rows).sort_values("score", ascending=False).reset_index(drop=True)


def analyze_weak_subjects(quizzes: list[dict[str, Any]]) -> pd.DataFrame:
    if not quizzes:
        return pd.DataFrame(columns=["subject", "average_score", "status"])
    frame = pd.DataFrame(quizzes)
    grouped = frame.groupby("subject")["score"].mean().reset_index(name="average_score")
    grouped["status"] = np.where(grouped["average_score"] < 70, "Needs revision", "Steady")
    return grouped.sort_values("average_score").reset_index(drop=True)


def make_weekly_plan(subjects: list[dict[str, Any]], hours_per_day: float, selected_ids: list[int], start_date: date | None = None) -> list[dict[str, Any]]:
    """Build short, balanced sessions with an urgency/difficulty-weighted rotation."""
    candidates = [s for s in subjects if int(s["id"]) in selected_ids]
    if not candidates or hours_per_day <= 0:
        return []
    today = start_date or date.today()
    sessions: list[dict[str, Any]] = []
    for day_offset in range(7):
        study_day = today + timedelta(days=day_offset)
        ranked = sorted(
            candidates,
            key=lambda s: (
                _priority_value(s["priority"])
                + int(s["difficulty"]) / 10
                + 1 / max((date.fromisoformat(s["exam_date"]) - study_day).days, 1)
            ),
            reverse=True,
        )
        remaining = hours_per_day
        start_minutes = 9 * 60
        slot = 0
        while remaining >= 0.5:
            subject = ranked[slot % len(ranked)]
            duration = min(1.0, remaining)
            sessions.append(
                {
                    "subject_id": subject["id"],
                    "subject": subject["name"],
                    "study_date": study_day.isoformat(),
                    "start_time": f"{start_minutes // 60:02d}:{start_minutes % 60:02d}",
                    "duration_hours": round(duration, 2),
                    "topic": "Revision" if slot > 0 else "Deep focus",
                }
            )
            start_minutes += int(duration * 60) + 15
            remaining -= duration
            slot += 1
            if slot >= len(ranked) * 2:
                break
    return sessions


def suggest_breaks(session_minutes: int, focus_score: int = 4) -> tuple[int, int]:
    focus_score = min(max(int(focus_score), 1), 5)
    interval = min(max(round(session_minutes * (0.5 + focus_score * 0.1)), 20), 60)
    return interval, max(5, round(interval / 5))


def generate_goals(subjects: list[dict[str, Any]]) -> dict[str, float]:
    weekly = sum(float(s.get("target_hours", 0)) for s in subjects)
    daily = min(max(weekly / 7, 1), 6)
    return {"daily_hours": round(daily, 1), "weekly_hours": round(weekly, 1)}

