# FILE: src/gates/gate3_anomaly.py
# LIBRARY: yes — pure gate logic, no I/O side effects
# CONFIG: none — all inputs passed as parameters
# __main__: none
# CALLER: run_pipeline.py

from dataclasses import dataclass
import pandas as pd
import numpy as np
from src.gates.contract_loader import DataContract


@dataclass 
class Gate3Result:
    passed: bool
    df_clean: pd.DataFrame
    df_quarantine: pd.DataFrame
    quarantine_reasons: list[str]


class AnomalyDetector:
    """
    Detects statistical outliers in a numeric series.
    Uses Z-score if sample >= 30, IQR otherwise.
    Returns boolean mask — True = outlier.
    """

    # configuration
    Z_THRESHOLD = 3.0
    IQR_MULTIPLIER = 1.5
    MIN_SAMPLE_FOR_ZSCORE = 30

    def detect(self, series: pd.Series) -> pd.Series:
        if len(series) >= self.MIN_SAMPLE_FOR_ZSCORE:
            return self._zscore(series)
        return self._iqr(series)

    def _zscore(self, series: pd.Series) -> pd.Series:
        mean = series.mean()
        std = series.std()
        if std == 0:
            return pd.Series(False, index=series.index)
        z = (series - mean) / std 
        # return anomalous value
        return z.abs() > self.Z_THRESHOLD

    def _iqr(self, series: pd.Series) -> pd.Series:
        q1 = series.quantile(0.25)
        q3 = series.quantile(0.75)
        iqr = q3 - q1 
        if iqr == 0:
            return pd.Series(False, index=series.index)
        lower = q1 - self.IQR_MULTIPLIER * iqr
        upper = q3 + self.IQR_MULTIPLIER * iqr 
        # return anomalous value
        return (series < lower) | (series > upper)


def run_gate3(df: pd.DataFrame, contract: DataContract) -> Gate3Result:
    """
    Gate 3 — Anomaly detection.
    Checks: subject length, body length, duplicate ticket_id.
    Never halts — anomalous rows quarantined, rest continue.
    """
    failed_mask = pd.Series(False, index=df.index)
    reasons = [""] * len(df)
    detector = AnomalyDetector()

    # --- subject length anomaly ---
    # is the subject anomaly based on its length
    subject_len = df["subject"].str.len().fillna(0)
    subject_outliers = detector.detect(subject_len)
    for idx in df[subject_outliers].index:
        reasons[idx] = (
            f"subject length anomaly: {subject_len[idx]} chars"
        )
    failed_mask |= subject_outliers

    # --- body length anomaly ---
    # is the body anomaly based on its length
    body_len = df["body"].str.len().fillna(0)
    body_outliers = detector.detect(body_len)
    for idx in df[body_outliers & ~subject_outliers].index:
        reasons[idx] = (
            f"body length anomaly: {body_len[idx]} chars"
        )
    failed_mask |= body_outliers

    # --- drop duplicate ticket_id ---
    duplicate_mask = df.duplicated(subset=["ticket_id"], keep="first")
    for idx in df[duplicate_mask].index:
        reasons[idx] = (
            f"duplicate ticket_id: {repr(df.at[idx, 'ticket_id'])}"
        )
    failed_mask |= duplicate_mask

    # separate data
    df_clean = df[~failed_mask].reset_index(drop=True)
    df_quarantine = df[failed_mask].reset_index(drop=True)
    quarantine_reasons = [r for r, m in zip(reasons, failed_mask) if m]

    return Gate3Result(
        passed=True,
        df_clean=df_clean,
        df_quarantine=df_quarantine,
        quarantine_reasons=quarantine_reasons,
    )