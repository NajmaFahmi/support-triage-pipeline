# support-triage-pipeline

An end-to-end data engineering pipeline that ingests raw customer support tickets, enforces data quality through a six-gate validation system, and routes each ticket to one of five support categories using sentence embeddings and vector similarity without any ML model training.

```
500 raw tickets → 6 quality gates → 473 clean tickets → 90.06% routing accuracy
```

---

## What this does

Support teams at SaaS companies deal with a simple but painful problem: tickets arrive with no category. Someone has to read each one and decide if it's a billing complaint, a bug report, or a feature request. At scale, that's unsustainable.

This pipeline automates the full flow:

1. **Validates** incoming tickets against a formal data contract
2. **Cleans** the data through layered quality gates (structural → schema → statistical → quality scoring)
3. **Generates** sentence embeddings from ticket text using a multilingual transformer model
4. **Routes** each ticket to the most semantically similar category via pgvector cosine similarity
5. **Audits** every run with a BigQuery quality history table

Building robust quality gates that can tell the difference between "this data is structurally invalid", "this row is statistically unusual", and "this text isn't rich enough for embedding".

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│  BRONZE LAYER  ·  data/raw/                                 │
│                                                             │
│  Raw CSV (500 tickets, ~6% injected noise)                  │
│       │                                                     │
│  ┌────▼──────────────────┐  ┌──────────────────────────┐    │
│  │  Gate 1               │  │  Gate 2                  │    │
│  │  Contract enforcement │ →│  Schema validation (GE)  │    │
│  │  · required columns   │  │  · column types          │    │
│  │  · SLA row count      │  │  · ticket_id format      │    │
│  │  HALT on fail         │  │  · allowed_values        │    │
│  └───────────────────────┘  └──────────────────────────┘    │
└─────────────────────────────────────────────────────────────┘
                    │ 488 rows pass
┌─────────────────────────────────────────────────────────────┐
│  SILVER LAYER  ·  data/silver/                              │
│                                                             │
│  ┌──────────────────────┐  ┌───────────────────────────┐    │
│  │  Gate 3              │  │  Gate 4                   │    │
│  │  Anomaly detection   │ →│  Quality scoring          │    │
│  │  · Z-score + IQR     │  │  · subject richness       │    │
│  │  · duplicate IDs     │  │  · body richness          │    │
│  │  row quarantine      │  │  · timeliness (per row)   │    │
│  └──────────────────────┘  └───────────────────────────┘    │
│                                                             │
│  ┌──────────────────────┐  ┌───────────────────────────┐    │
│  │  Gate 5              │  │  Gate 6                   │    │
│  │  Silver GE check     │ →│  BigQuery audit trail     │    │
│  │  · all cols present  │  │  · non-blocking           │    │
│  │  · no nulls          │  │  · quality_history_stp    │    │
│  │  HALT on fail        │  └───────────────────────────┘    │
│  └──────────────────────┘                                   │
└─────────────────────────────────────────────────────────────┘
                    │ 473 rows validated
┌─────────────────────────────────────────────────────────────┐
│  GOLD LAYER  ·  data/gold/                                  │
│                                                             │
│  Embedding generation                                       │
│  paraphrase-multilingual-MiniLM-L12-v2 (384-dim)            │
│       │                                                     │
│  Semantic routing via pgvector cosine similarity            │
│  Reference vectors averaged from category_label groups      │
│       │                                                     │
│  473 tickets · predicted_category · 90.06% accuracy         │
└─────────────────────────────────────────────────────────────┘
```

---

## Gate design

Each gate has one responsibility. No two gates check the same thing.

| Gate | Tool | Responsibility | Fail behavior |
|------|------|---------------|---------------|
| Gate 1 | Custom `ContractEnforcer` | Required columns present · row count ≥ SLA min | Pipeline halt |
| Gate 2 | Great Expectations | Column types · `ticket_id` regex · `created_at` parseability · `allowed_values` for categoricals | Type error → halt · format error → row quarantine |
| Gate 3 | Z-score + IQR | Text length outliers · duplicate `ticket_id` | Row quarantine |
| Gate 4 | Custom scorer | Subject richness · body richness · timeliness per row | Label only — no halt, no quarantine |
| Gate 5 | Great Expectations | Silver output valid before embedding (`quality_score`, `quality_label` present · no nulls) | Pipeline halt |
| Gate 6 | BigQuery client | Write run metrics to `quality_history_stp` audit table | Non-blocking |

- **Structural problems** (missing column, wrong type) → the whole batch is unusable → halt
- **Row-level noise** (bad format, statistical outlier) → that specific row is unusable → quarantine it, continue
- **Quality signals** (low text richness, stale ticket) → the row is usable but should be flagged → label and pass

---

## Data contract

The pipeline enforces a YAML data contract at every gate. The contract is the single source of truth for column specs, quality thresholds, and SLA requirements.

```yaml
version: "1.0.0"
dataset: support_tickets
owner: data-engineering

columns:
  - name: ticket_id
    type: string
    nullable: false
    # enforced: regex TKT-[A-Z0-9]{8} at Gate 2

  - name: created_at
    type: timestamp
    nullable: false

  - name: priority
    type: string
    nullable: false
    allowed_values: ["low", "medium", "high", "critical"]
    # enforced: allowed_values check at Gate 2

  - name: customer_tier
    type: string
    nullable: false
    allowed_values: ["free", "starter", "pro", "enterprise"]

  # ... (subject, body, category_label)

quality:
  min_completeness: 0.95
  max_duplicate_rate: 0.02
  min_text_length:
    subject: 5
    body: 10

sla:
  max_freshness_hours: 24
  min_rows_per_run: 10
```

---

## Run results

Pipeline output on 500 synthetic tickets with ~6% injected noise:

```
Raw input        500 rows
Gate 2 quarantine  12 rows  (bad ticket_id · invalid priority/customer_tier)
Gate 3 quarantine  15 rows  (text length anomalies · duplicate IDs)
─────────────────────────────
Silver             473 rows  → saved as parquet
Gold               473 rows  → embedded + routed
Routing accuracy   90.06%    (predicted_category vs ground truth category_label)
```

Quality scores on Silver (all `WARN` — expected, since synthetic data is 30 days old and timeliness gate uses a 24h SLA window):

```
PASS   0  ·  WARN  473  ·  FAIL  0
```

BigQuery `quality_history_stp` after two runs:

```
run_id                               run_at               total  passed  warned  failed  quarantined
5cf1e969-d950-4ca1-a773-b4e9e754b3d1 2026-08-30 13:43:28  473    0       473     0       27
07ed3509-1f30-4d7c-a971-9718479b0dd6 2026-09-05 03:05:35  473    0       473     0       27
```

---

## Project structure

```
support-triage-pipeline/
│
├── contracts/
│   └── tickets_contract.yaml      # data contract — single source of truth
│
├── data/
│   ├── raw/                       # input CSV (gitignored)
│   ├── quarantine/                # failed rows, written by run_pipeline.py
│   ├── silver/                    # cleaned + scored parquet output
│   └── gold/                      # embedded + routed parquet output
│
├── scripts/
│   └── generate_data.py           # synthetic data generator
│
├── src/
│   ├── gates/
│   │   ├── contract_loader.py     # YAML → DataContract dataclass
│   │   ├── contract_enforcer.py   # enforcer (pure reporter — never mutates)
│   │   ├── gate1_contract.py      # Gate 1 orchestrator
│   │   ├── gate2_schema.py        # GE type + format + allowed_values check
│   │   ├── gate3_anomaly.py       # Z-score + IQR + duplicate detection
│   │   ├── gate4_quality.py       # 3-dimension quality scorer
│   │   ├── gate5_ge_post.py       # Silver GE validation
│   │   └── gate6_history.py       # BigQuery audit trail
│   └── jobs/
│       └── embed_and_route.py     # embedding + pgvector routing
│
└── run_pipeline.py                # orchestrator — all config lives here
```

One design rule enforced throughout: `src/gates/` and `src/jobs/` are pure libraries; no hardcoded config, no `__main__`, no I/O beyond their explicit outputs. All dataset-specific values (paths, table names, model names, connection strings) live in `run_pipeline.py` only.

---

## Tech stack

| Layer | Tools |
|-------|-------|
| Data validation | Great Expectations 1.21.0 |
| Data contract | Custom YAML parser + Python dataclasses |
| Anomaly detection | Z-score + IQR (NumPy) |
| Embedding model | `paraphrase-multilingual-MiniLM-L12-v2` (sentence-transformers) |
| Vector similarity | pgvector (PostgreSQL 16) |
| Audit trail | Google Cloud BigQuery |
| Storage | Apache Parquet (pyarrow) |
| Language | Python 3.11.16 |

---

## Setup

**Prerequisites:** Python 3.11+, PostgreSQL 16 with pgvector, GCP project with BigQuery access

```bash
# Clone and set up environment
git clone https://github.com/NajmaFahmi/support-triage-pipeline.git
cd support-triage-pipeline
python -m venv venv_stp
source venv_stp/bin/activate
pip install pandas pyyaml great-expectations==1.21.0 \
            sentence-transformers psycopg2-binary \
            google-cloud-bigquery pyarrow

# Set up pgvector table
psql -d your_database -c "CREATE EXTENSION IF NOT EXISTS vector;"
psql -d your_database -c "
  CREATE TABLE IF NOT EXISTS category_references (
    category  TEXT PRIMARY KEY,
    embedding vector(384)
  );"

# Generate synthetic data
python scripts/generate_data.py

# Update config in run_pipeline.py (PG_CONN_STRING, BQ_PROJECT_ID, etc.)
# then run the full pipeline
python run_pipeline.py
```

---

## Repository

**GitHub:** [NajmaFahmi/support-triage-pipeline](https://github.com/NajmaFahmi/support-triage-pipeline)
