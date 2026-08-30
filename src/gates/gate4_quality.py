# FILE: src/gates/gate4_quality.py
# LIBRARY: yes — pure gate logic, no I/O side effects
# CONFIG: none — all inputs passed as parameters
# __main__: none
# CALLER: run_pipeline.py

from dataclasses import dataclass, field
from datetime import datetime, timezone

import pandas as pd

from src.gates.contract_loader import DataContract


@dataclass
class Gate4Result:
    passed: bool
    df: pd.DataFrame
    summary: dict


def _subject_richness(subject: str, min_words: int = 3) -> float:
    if not isinstance(subject, str) or not subject.strip():
        return 0.0
    words = subject.strip().split()
    if len(words) < min_words:
        return 0.0
    unique_ratio = len(set(words)) / len(words)
    return 1.0 if unique_ratio >= 0.5 else 0.0


def _body_richness(body: str, min_words: int = 5) -> float:
    if not isinstance(body, str) or not body.strip():
        return 0.0
    words = body.strip().split()
    if len(words) < min_words:
        return 0.0
    unique_ratio = len(set(words)) / len(words)
    return 1.0 if unique_ratio >= 0.5 else 0.0


def _timeliness(created_at, max_freshness_hours: int) -> float:
    if pd.isna(created_at):
        return 0.0
    now = datetime.now(timezone.utc)
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    age_hours = (now - created_at).total_seconds() / 3600
    return 1.0 if age_hours <= max_freshness_hours else 0.0


def _label(score: float) -> str:
    if score >= 0.67:
        return "PASS"
    if score >= 0.33:
        return "WARN"
    return "FAIL"


def run_gate4(df: pd.DataFrame, contract: DataContract) -> Gate4Result:
    """
    Gate 4 — Quality scoring.
    Scores each row across 3 dimensions: subject richness, body richness, timeliness.
    Never halts — all rows continue with quality_score and quality_label attached.
    """
    max_freshness_hours = contract.sla.max_freshness_hours

    created_at_parsed = pd.to_datetime(df["created_at"], errors="coerce", utc=True)

    scores = []
    for i, row in df.iterrows():
        s = (
            _subject_richness(row["subject"])
            + _body_richness(row["body"])
            + _timeliness(created_at_parsed.iloc[i], max_freshness_hours)
        ) / 3
        scores.append(round(s, 4))

    df = df.copy()
    df["quality_score"] = scores
    df["quality_label"] = [_label(s) for s in scores]

    counts = df["quality_label"].value_counts().to_dict()
    summary = {
        "total": len(df),
        "PASS": counts.get("PASS", 0),
        "WARN": counts.get("WARN", 0),
        "FAIL": counts.get("FAIL", 0),
    }

    return Gate4Result(passed=True, df=df, summary=summary)