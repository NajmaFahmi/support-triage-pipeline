# FILE: src/gates/gate6_history.py
# LIBRARY: yes — pure gate logic, no I/O side effects beyond BQ write
# CONFIG: none — all inputs passed as parameters
# __main__: none
# CALLER: run_pipeline.py

from dataclasses import dataclass, field
from datetime import datetime, timezone
import uuid

import pandas as pd
from google.cloud import bigquery


@dataclass 
class Gate6Result:
    passed: bool 
    written: bool 
    run_id: str 
    error: str = ""


def run_gate6(
        df_silver: pd.DataFrame,
        quarantine_count: int,
        project_id: str,
        dataset_id: str,
        table_id: str,
) -> Gate6Result:
    """
    Gate 6 — BigQuery quality history.
    Writes one row per pipeline run to the quality_history audit table.
    Non-blocking: errors are logged, pipeline always continues.
    """
    run_id = str(uuid.uuid4())
    run_at = datetime.now(timezone.utc)

    label_counts = df_silver["quality_label"].value_counts().to_dict()

    row = {
        "run_id":      run_id,
        "run_at":      run_at.isoformat(),  # sudah string
        "total_rows":  int(len(df_silver)),
        "passed":      int(label_counts.get("PASS", 0)),
        "warned":      int(label_counts.get("WARN", 0)),
        "failed":      int(label_counts.get("FAIL", 0)),
        "quarantined": int(quarantine_count),
    }

    table_ref = f"{project_id}.{dataset_id}.{table_id}"

    try:
        client = bigquery.Client(project=project_id)
        errors = client.insert_rows_json(table_ref, [row])
        if errors:
            return Gate6Result(
                passed=True,
                written=False,
                run_id=run_id,
                error=f"BQ insert errors: {errors}",
            )
        return Gate6Result(
            passed=True,
            written=True,
            run_id=run_id,
        )
    except Exception as e:
        return Gate6Result(
            passed=True,
            written=False,
            run_id=run_id,
            error=str(e),
        )