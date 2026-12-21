[![FinOpsFlow Tests](https://github.com/Gurusai-Borra/finopsflow/actions/workflows/tests.yml/badge.svg)](https://github.com/Gurusai-Borra/finopsflow/actions/workflows/tests.yml)

# FinOpsFlow — Cloud Cost Intelligence & Unit Economics Engine

**FinOpsFlow** is a local cloud FinOps and unit economics analytics pipeline that standardizes multi-cloud billing data into the **FinOps Open Cost and Usage Specification (FOCUS 1.0)** schema, queries billing data in **DuckDB**, joins daily spend with user telemetry to model unit economics, detects spend/unit-cost anomalies with **Isolation Forest**, and renders an interactive **Plotly** dashboard.

## Architecture & Pipeline Stages

1. **Raw Billing Generation (`generate_billing.py`)**: Produces chunked, memory-safe synthetic multi-cloud billing records (`AWS` CUR and `Azure`) in Apache Parquet format under `data/raw/`, with support for a configurable spike day/multiplier.
2. **FOCUS 1.0 Normalization (`finopsflow_pipeline.py`)**: Standardizes raw billing columns into **FOCUS 1.0** fields (`ProviderName`, `ServiceCategory`, `EffectiveCost`, billing dates), runs schema/speed audits, and writes Parquet outputs under `data/focus/`.
3. **User Telemetry Generation (`generate_telemetry.py`)**: Generates daily active user counts (`free_users`, `premium_users`, `total_users`).
4. **Unit Economics Modeling (`build_unit_economics.py`)**: Joins daily effective spend with active user telemetry in `finopsflow.duckdb` to compute `daily_effective_cost`, `cost_per_user`, and `cost_per_premium_user` in `unit_economics`.
5. **Anomaly Detection (`detect_anomalies.py`)**: Runs `scikit-learn` `IsolationForest` against spend, rolling baseline, and unit-cost signals, materializing `anomaly_score` and `is_anomaly` flags into `cost_anomalies` in `finopsflow.duckdb`.
6. **Interactive Dashboard (`dashboard/build_dashboard.py`)**: Queries `finopsflow.duckdb` and `data/focus/` to build `dashboard/finopsflow_dashboard.html` with daily spend + anomaly markers, unit cost trends, and provider/service category breakdowns.
7. **End-to-End Orchestrator (`run_pipeline.py`)**: Runs stages 1–6 sequentially, executes DuckDB integrity checks, and prints a runtime and metrics summary.

## Project Structure

```text
finopsflow/
├── .github/workflows/tests.yml
├── dashboard/
│   ├── build_dashboard.py
│   └── finopsflow_dashboard.html
├── tests/
│   └── test_pipeline.py
├── generate_billing.py
├── finopsflow_pipeline.py
├── generate_telemetry.py
├── build_unit_economics.py
├── detect_anomalies.py
├── run_pipeline.py
├── requirements.txt
├── README.md
└── .gitignore