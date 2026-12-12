import argparse
import os
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq


FOCUS_REQUIRED_COLUMNS = [
    "BillingPeriodStart",
    "BillingPeriodEnd",
    "ChargePeriodStart",
    "ChargePeriodEnd",
    "ProviderName",
    "BillingAccountId",
    "ServiceName",
    "ServiceCategory",
    "RegionId",
    "ResourceId",
    "BilledCost",
    "EffectiveCost",
    "BillingCurrency",
    "Tags",
]


def _map_service_category(service_name: str, usage_type: str = "") -> str:
    text = f"{service_name} {usage_type}".lower()
    if any(k in text for k in ["ec2", "compute", "virtual machine", "boxusage", "lambda", "aks", "eks"]):
        return "Compute"
    if any(k in text for k in ["s3", "blob", "storage", "ebs", "managed disk", "vault"]):
        return "Storage"
    if any(k in text for k in ["rds", "sql", "database", "cosmos", "dynamodb", "postgres", "mysql"]):
        return "Databases"
    if any(k in text for k in ["vpc", "vnet", "network", "bandwidth", "NAT", "load balancer", "dns"]):
        return "Networking"
    return "Other"


def _normalize_aws(aws_df: pd.DataFrame) -> pd.DataFrame:
    if aws_df.empty:
        return pd.DataFrame(columns=FOCUS_REQUIRED_COLUMNS)

    usage_start = pd.to_datetime(
        aws_df.get("lineItem/UsageStartDate", aws_df.get("UsageStartDate", pd.Timestamp.utcnow())),
        utc=True,
        errors="coerce",
    )
    usage_end = pd.to_datetime(
        aws_df.get("lineItem/UsageEndDate", aws_df.get("UsageEndDate", usage_start + pd.Timedelta(hours=1))),
        utc=True,
        errors="coerce",
    )

    billed_cost = pd.to_numeric(
        aws_df.get("lineItem/UnblendedCost", aws_df.get("UnblendedCost", 0.0)),
        errors="coerce",
    ).fillna(0.0)
    effective_cost = pd.to_numeric(
        aws_df.get("pricing/effectiveCost", aws_df.get("lineItem/UnblendedCost", billed_cost)),
        errors="coerce",
    ).fillna(billed_cost)

    service_name = aws_df.get(
        "product/ProductName",
        aws_df.get("lineItem/ProductCode", pd.Series(["Amazon Web Services"] * len(aws_df))),
    ).astype(str)
    usage_type = aws_df.get("lineItem/UsageType", pd.Series([""] * len(aws_df))).astype(str)

    out = pd.DataFrame(
        {
            "BillingPeriodStart": usage_start.dt.to_period("M").dt.to_timestamp().dt.tz_localize("UTC"),
            "BillingPeriodEnd": (usage_start.dt.to_period("M").dt.to_timestamp() + pd.offsets.MonthEnd(1)).dt.tz_localize("UTC"),
            "ChargePeriodStart": usage_start,
            "ChargePeriodEnd": usage_end,
            "ProviderName": "AWS",
            "BillingAccountId": aws_df.get("lineItem/UsageAccountId", pd.Series(["aws-account-001"] * len(aws_df))).astype(str),
            "ServiceName": service_name,
            "ServiceCategory": [
                _map_service_category(s, u) for s, u in zip(service_name, usage_type)
            ],
            "RegionId": aws_df.get("product/region", aws_df.get("Region", pd.Series(["us-east-1"] * len(aws_df)))).astype(str),
            "ResourceId": aws_df.get("lineItem/ResourceId", pd.Series(["arn:aws:resource"] * len(aws_df))).astype(str),
            "BilledCost": billed_cost.astype(float),
            "EffectiveCost": effective_cost.astype(float),
            "BillingCurrency": aws_df.get("lineItem/CurrencyCode", pd.Series(["USD"] * len(aws_df))).astype(str),
            "Tags": aws_df.get("resourceTags/env", pd.Series(["prod"] * len(aws_df))).astype(str),
        }
    )
    return out[FOCUS_REQUIRED_COLUMNS]


def _normalize_azure(az_df: pd.DataFrame) -> pd.DataFrame:
    if az_df.empty:
        return pd.DataFrame(columns=FOCUS_REQUIRED_COLUMNS)

    usage_date = pd.to_datetime(
        az_df.get("UsageDateTime", az_df.get("Date", pd.Timestamp.utcnow())),
        utc=True,
        errors="coerce",
    )
    end_date = usage_date + pd.Timedelta(hours=1)

    billed_cost = pd.to_numeric(
        az_df.get("CostInBillingCurrency", az_df.get("PreTaxCost", 0.0)),
        errors="coerce",
    ).fillna(0.0)
    effective_cost = pd.to_numeric(
        az_df.get("EffectiveCost", az_df.get("CostInBillingCurrency", billed_cost)),
        errors="coerce",
    ).fillna(billed_cost)

    service_name = az_df.get(
        "MeterCategory",
        az_df.get("ServiceName", pd.Series(["Microsoft Azure"] * len(az_df))),
    ).astype(str)
    sub_category = az_df.get("MeterSubCategory", pd.Series([""] * len(az_df))).astype(str)

    out = pd.DataFrame(
        {
            "BillingPeriodStart": usage_date.dt.to_period("M").dt.to_timestamp().dt.tz_localize("UTC"),
            "BillingPeriodEnd": (usage_date.dt.to_period("M").dt.to_timestamp() + pd.offsets.MonthEnd(1)).dt.tz_localize("UTC"),
            "ChargePeriodStart": usage_date,
            "ChargePeriodEnd": end_date,
            "ProviderName": "Azure",
            "BillingAccountId": az_df.get("BillingAccountId", az_df.get("SubscriptionId", pd.Series(["az-sub-001"] * len(az_df)))).astype(str),
            "ServiceName": service_name,
            "ServiceCategory": [
                _map_service_category(s, u) for s, u in zip(service_name, sub_category)
            ],
            "RegionId": az_df.get("ResourceLocation", az_df.get("Region", pd.Series(["eastus"] * len(az_df)))).astype(str),
            "ResourceId": az_df.get("ResourceId", pd.Series(["/subscriptions/sub/resource"] * len(az_df))).astype(str),
            "BilledCost": billed_cost.astype(float),
            "EffectiveCost": effective_cost.astype(float),
            "BillingCurrency": az_df.get("BillingCurrencyCode", pd.Series(["USD"] * len(az_df))).astype(str),
            "Tags": az_df.get("Tags", pd.Series(["prod"] * len(az_df))).astype(str),
        }
    )
    return out[FOCUS_REQUIRED_COLUMNS]


def _write_chunked_focus_parquet(input_path: Path, normalizer_fn, writer: pq.ParquetWriter, chunk_size: int = 250_000) -> int:
    if not input_path.exists():
        print(f"[WARN] Missing raw file: {input_path} — skipping.")
        return 0

    parquet_file = pq.ParquetFile(input_path)
    total_written = 0

    for batch in parquet_file.iter_batches(batch_size=chunk_size):
        raw_df = batch.to_pandas()
        focus_df = normalizer_fn(raw_df)
        if focus_df.empty:
            continue
        table = pa.Table.from_pandas(focus_df, preserve_index=False)
        if writer is None:
            writer = pq.ParquetWriter(str(writer_target), table.schema, compression="snappy")
        writer.write_table(table)
        total_written += len(focus_df)

    return total_written


def run_normalize(raw_dir: Path, focus_out: Path) -> None:
    global writer_target
    focus_out.parent.mkdir(parents=True, exist_ok=True)
    writer_target = focus_out

    aws_path = raw_dir / "aws_cur.parquet"
    az_path = raw_dir / "azure_billing.parquet"

    writer = None
    total_rows = 0

    for path, fn in [(aws_path, _normalize_aws), (az_path, _normalize_azure)]:
        if not path.exists():
            print(f"[WARN] {path} not found; skipping.")
            continue
        pf = pq.ParquetFile(path)
        for batch in pf.iter_batches(batch_size=250_000):
            focus_df = fn(batch.to_pandas())
            if focus_df.empty:
                continue
            table = pa.Table.from_pandas(focus_df, preserve_index=False)
            if writer is None:
                writer = pq.ParquetWriter(str(focus_out), table.schema, compression="snappy")
            writer.write_table(table)
            total_rows += len(focus_df)

    if writer is not None:
        writer.close()

    print(f"[OK] Normalized {total_rows:,} billing rows into FOCUS 1.0 schema at: {focus_out}")


def run_audit(focus_path: Path, db_path: Path) -> None:
    if not focus_path.exists():
        raise FileNotFoundError(
            f"Normalized FOCUS file not found at {focus_path}. Run `python finopsflow_pipeline.py normalize` first."
        )

    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))

    con.execute(f"""
        CREATE OR REPLACE VIEW focus_billing AS
        SELECT * FROM read_parquet('{focus_path.as_posix()}');
    """)

    actual_cols = [row[0] for row in con.execute("DESCRIBE focus_billing").fetchall()]
    missing_cols = [col for col in FOCUS_REQUIRED_COLUMNS if col not in actual_cols]
    if missing_cols:
        raise ValueError(f"FOCUS 1.0 schema audit failed. Missing columns: {missing_cols}")

    null_check = con.execute("""
        SELECT
            COUNT(*) AS total_rows,
            COUNT(*) FILTER (WHERE EffectiveCost IS NULL OR BilledCost IS NULL) AS null_cost_rows,
            COUNT(*) FILTER (WHERE ProviderName IS NULL OR TRIM(ProviderName) = '') AS empty_provider_rows,
            ROUND(SUM(EffectiveCost), 2) AS total_effective_cost
        FROM focus_billing;
    """).fetchone()

    t0 = time.perf_counter()
    summary_df = con.execute("""
        SELECT
            ProviderName,
            ServiceCategory,
            COUNT(*) AS row_count,
            ROUND(SUM(EffectiveCost), 2) AS effective_cost
        FROM focus_billing
        GROUP BY ProviderName, ServiceCategory
        ORDER BY effective_cost DESC;
    """).df()
    elapsed_ms = (time.perf_counter() - t0) * 1000

    con.close()

    print("=== FinOpsFlow FOCUS 1.0 & DuckDB Audit ===")
    print(f"Schema check       : PASS ({len(FOCUS_REQUIRED_COLUMNS)} required FOCUS 1.0 columns present)")
    print(f"Total rows         : {null_check[0]:,}")
    print(f"Null cost rows     : {null_check[1]:,}")
    print(f"Empty provider rows: {null_check[2]:,}")
    print(f"Total EffectiveCost: ${null_check[3]:,.2f}")
    print(f"Aggregation query  : {elapsed_ms:.1f} ms")
    print("\nSpend by Provider & ServiceCategory:")
    print(summary_df.to_string(index=False))


def run_all_stub(raw_dir: Path, focus_out: Path, db_path: Path) -> None:
    run_normalize(raw_dir, focus_out)
    run_audit(focus_out, db_path)
    print("[INFO] Unit economics, anomaly detection, and dashboard stages can now build on `focus_billing` in DuckDB.")


def main() -> None:
    parser = argparse.ArgumentParser(description="FinOpsFlow FOCUS 1.0 normalization and DuckDB audit CLI")
    parser.add_argument(
        "command",
        choices=["normalize", "audit", "all"],
        help="Pipeline stage to execute",
    )
    parser.add_argument("--raw-dir", default="data/raw", help="Directory containing raw AWS/Azure Parquet files")
    parser.add_argument("--focus-out", default="data/focus/focus_billing.parquet", help="Output path for FOCUS 1.0 Parquet")
    parser.add_argument("--db-path", default="finopsflow.duckdb", help="DuckDB database file path")
    args = parser.parse_args()

    raw_dir = Path(args.raw_dir)
    focus_out = Path(args.focus_out)
    db_path = Path(args.db_path)

    if args.command == "normalize":
        run_normalize(raw_dir, focus_out)
    elif args.command == "audit":
        run_audit(focus_out, db_path)
    elif args.command == "all":
        run_all_stub(raw_dir, focus_out, db_path)


if __name__ == "__main__":
    main()