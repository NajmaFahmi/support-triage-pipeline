# FILE: run_pipeline.py
# LIBRARY: no — orchestrator, entry point
# CONFIG: all pipeline config hardcoded here
# __main__: yes
# CALLER: developer / Airflow DAG

import os
from datetime import datetime
from pathlib import Path

import pandas as pd

from src.gates.contract_loader import ContractLoader
from src.gates.gate1_contract import run_gate1
from src.gates.gate2_schema import run_gate2
from src.gates.gate3_anomaly import run_gate3
from src.gates.gate4_quality import run_gate4
from src.gates.gate5_ge_post import run_gate5
from src.gates.gate6_history import run_gate6
from src.jobs.embed_and_route import run_embed_and_route

# ── CONFIG ──────────────────────────────────────────────
CONTRACT_PATH   = "contracts/tickets_contract.yaml"
RAW_DATA_PATH   = "data/raw/tickets.csv"
QUARANTINE_PATH = Path("data/quarantine")
SILVER_PATH     = Path("data/silver")
GOLD_PATH       = Path("data/gold")

BQ_PROJECT_ID   = "najma-de-learning"
BQ_DATASET_ID   = "retailco_raw"
BQ_TABLE_ID     = "quality_history_stp"

MODEL_NAME      = "paraphrase-multilingual-MiniLM-L12-v2"
PG_CONN_STRING  = "host=localhost dbname=latihan_de user=najma"
# ────────────────────────────────────────────────────────


def main() -> None:
    run_at = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    print(f"\n{'='*60}")
    print(f"support-triage-pipeline  |  run {run_at}")
    print(f"{'='*60}\n")

    # Create output directories
    QUARANTINE_PATH.mkdir(parents=True, exist_ok=True)
    SILVER_PATH.mkdir(parents=True, exist_ok=True)
    GOLD_PATH.mkdir(parents=True, exist_ok=True)

    # ── Load raw data ──
    print("[1/9] Loading raw data...")
    df_raw = pd.read_csv(RAW_DATA_PATH)
    print(f"      {len(df_raw)} rows loaded from {RAW_DATA_PATH}")

    # ── Load contract ──
    print("[2/9] Loading contract...")
    contract = ContractLoader(CONTRACT_PATH).load()
    print(f"      Contract v{contract.version} loaded — {len(contract.columns)} columns")

    # ── Gate 1: Contract enforcement ──
    print("\n[3/9] Gate 1 — Contract enforcement...")
    g1 = run_gate1(df_raw, CONTRACT_PATH)
    if g1.result.violations:
        for v in g1.result.violations:
            print(f"      ⚠  {v}")
    if not g1.passed:
        df_raw.to_csv(QUARANTINE_PATH / f"gate1_{run_at}.csv", index=False)
        print(f"  HALT — all {len(g1.df_quarantine)} rows quarantined")
        return
    print(f"      PASS — {len(g1.df_clean)} rows continue")

    # ── Gate 2: Schema validation ──
    print("\n[4/9] Gate 2 — Schema validation...")
    g2 = run_gate2(g1.df_clean, contract)
    if len(g2.df_quarantine):
        g2.df_quarantine.to_csv(
            QUARANTINE_PATH / f"gate2_{run_at}.csv", index=False
        )
        print(f"      {len(g2.df_quarantine)} rows quarantined → gate2_{run_at}.csv")
    if not g2.passed:
        print(f"  HALT — {g2.halt_reason}")
        return
    print(f"      PASS — {len(g2.df_clean)} rows continue")

    # ── Gate 3: Anomaly detection ──
    print("\n[5/9] Gate 3 — Anomaly detection...")
    g3 = run_gate3(g2.df_clean, contract)
    if len(g3.df_quarantine):
        g3.df_quarantine.to_csv(
            QUARANTINE_PATH / f"gate3_{run_at}.csv", index=False
        )
        print(f"      {len(g3.df_quarantine)} rows quarantined → gate3_{run_at}.csv")
    print(f"      PASS — {len(g3.df_clean)} rows continue")

    # ── Gate 4: Quality scoring ──
    print("\n[6/9] Gate 4 — Quality scoring...")
    g4 = run_gate4(g3.df_clean, contract)
    print(f"      PASS/WARN/FAIL: {g4.summary['PASS']}/{g4.summary['WARN']}/{g4.summary['FAIL']}")

    # ── Gate 5: Silver GE validation ──
    print("\n[7/9] Gate 5 — Silver GE validation...")
    g5 = run_gate5(g4.df, contract)
    if not g5.passed:
        g4.df.to_csv(QUARANTINE_PATH / f"gate5_{run_at}.csv", index=False)
        print(f"  HALT — {g5.halt_reason}")
        return
    print(f"      PASS — {len(g5.df_clean)} rows validated")

    # ── Gate 6: BigQuery quality history ──
    print("\n[8/9] Gate 6 — BigQuery quality history...")
    quarantine_total = (
        len(g2.df_quarantine) + len(g3.df_quarantine)
    )
    g6 = run_gate6(
        df_silver=g5.df_clean,
        quarantine_count=quarantine_total,
        project_id=BQ_PROJECT_ID,
        dataset_id=BQ_DATASET_ID,
        table_id=BQ_TABLE_ID,
    )
    if g6.written:
        print(f"      Written — run_id: {g6.run_id}")
    else:
        print(f"      WARNING — BQ write failed: {g6.error}")

    # ── Save Silver ──
    silver_path = SILVER_PATH / f"silver_{run_at}.parquet"
    g5.df_clean.to_parquet(silver_path, index=False)
    print(f"\n      Silver saved → {silver_path}")

    # ── Embed + route ──
    print("\n[9/9] Embedding and routing...")
    embed_result = run_embed_and_route(
        df_silver=g5.df_clean,
        model_name=MODEL_NAME,
        pg_conn_string=PG_CONN_STRING,
    )

    # ── Save Gold ──
    gold_path = GOLD_PATH / f"gold_{run_at}.parquet"
    embed_result.df_gold.to_parquet(gold_path, index=False)

    # ── Summary ──
    print(f"\n{'='*60}")
    print(f"Pipeline complete  |  run {run_at}")
    print(f"  Raw rows       : {len(df_raw)}")
    print(f"  Quarantined    : {quarantine_total}")
    print(f"  Silver rows    : {len(g5.df_clean)}")
    print(f"  Gold rows      : {len(embed_result.df_gold)}")
    print(f"  Accuracy       : {embed_result.accuracy:.2%}")
    print(f"  Silver path    : {silver_path}")
    print(f"  Gold path      : {gold_path}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()