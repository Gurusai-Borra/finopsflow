# FinOpsFlow: Cloud Cost Intelligence & Unit Economics Engine

**FinOpsFlow** is an end-to-end cloud financial operations (FinOps) and unit economics analytics pipeline built to standardize multi-cloud billing data into the **FinOps Open Cost and Usage Specification (FOCUS 1.0)** schema, query millions of billing rows with sub-second latency in **DuckDB**, model daily unit costs with **dbt**, detect cost anomalies via **Isolation Forest**, and visualize spend allocation in an executive dashboard.

## Architecture & Pipeline

1. **Multi-Cloud Billing Ingestion (`generate_billing.py`)**
   - Generates chunked, memory-safe AWS Cost & Usage Report (CUR) and Azure billing datasets in Apache Parquet format (`10M+` rows supported).
   - Injects a controlled `1.4x` compute spend spike after a configurable `--spike-day` to validate unit-cost attribution and anomaly alerting.
2. **FOCUS 1.0 Standardization & OLAP (`finopsflow_pipeline.py`)**
   - Normalizes vendor-specific billing fields (`lineItem/UnblendedCost`, `CostInBillingCurrency`, resource tags) into the unified FOCUS 1.0 `EffectiveCost` schema.
   - Validates mandatory FOCUS columns, non-null constraints, and sub-second monthly aggregations in DuckDB.
3. **Unit Economics Modeling (`dbt` / DuckDB SQL)**
   - Joins normalized daily cloud spend with Daily Active Users (`free_users` and `premium_users`) to compute `cost_per_user` and weighted `cost_per_premium_user`.
4. **Anomaly Detection & Executive Dashboard**
   - Uses `IsolationForest` against a trailing 7-day baseline to flag unexpected service cost spikes and send JSON webhook alerts.
   - Renders interactive Plotly **Sankey**, **Waterfall**, and **Unit Cost Trend** visualizations (`output/dashboard.html`).

## Project Structure

```text
finopsflow/
├── generate_billing.py      # Week 1: Chunked AWS CUR & Azure Parquet data generator
├── finopsflow_pipeline.py   # Weeks 2-4: FOCUS normalization, audit, dbt models, anomaly detection & dashboard
├── requirements.txt         # Python dependencies
├── README.md                # Project documentation
└── .gitignore               # Excludes virtual environments, local Parquet datasets, and DuckDB files

# 1. Install dependencies
pip install numpy pandas pyarrow duckdb dbt-duckdb scikit-learn plotly

# 2. Generate mock AWS CUR and Azure billing Parquet files
python generate_billing.py --rows 5000000 --out data/raw

# 3. Normalize to FOCUS 1.0 & run mid-review schema/speed audit
python finopsflow_pipeline.py normalize
python finopsflow_pipeline.py audit

# 4. Generate user telemetry, build unit economics models, detect spikes & render dashboard
python finopsflow_pipeline.py all

