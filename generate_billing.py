"""
FinOpsFlow - Week 1: mock billing data generator.

Creates obfuscated AWS CUR-style and Azure-style billing data as Parquet.
Writes in chunks so 10M+ rows never sit in memory at once.

Usage:
    pip install numpy pandas pyarrow
    python generate_billing.py --rows 5000000 --out data/raw

Output:
    data/raw/aws_cur.parquet
    data/raw/azure_billing.parquet

A cost spike (x1.4 on compute) is injected after --spike-day so that
Week 4 anomaly detection and the "deployment raised unit cost" demo work.
"""
import argparse
import os

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

RNG = np.random.default_rng(42)

# ---- AWS: (ProductCode, ProductName, usage type, base unit rate) ----
AWS_SERVICES = [
    ("AmazonEC2", "Amazon Elastic Compute Cloud", "BoxUsage:m5.large", 0.096),
    ("AmazonEC2", "Amazon Elastic Compute Cloud", "BoxUsage:c5.xlarge", 0.170),
    ("AmazonS3", "Amazon Simple Storage Service", "TimedStorage-ByteHrs", 0.023),
    ("AmazonRDS", "Amazon Relational Database Service", "InstanceUsage:db.r5.large", 0.240),
    ("AWSLambda", "AWS Lambda", "Lambda-GB-Second", 0.0000167),
    ("AmazonCloudFront", "Amazon CloudFront", "DataTransfer-Out-Bytes", 0.085),
]
AWS_REGIONS = ["us-east-1", "us-west-2", "eu-west-1", "ap-south-1"]

# ---- Azure: (MeterCategory, MeterSubCategory, base unit rate) ----
AZURE_SERVICES = [
    ("Virtual Machines", "Dsv3 Series", 0.096),
    ("Virtual Machines", "Fsv2 Series", 0.169),
    ("Storage", "Hot LRS", 0.020),
    ("SQL Database", "Gen5 vCore", 0.250),
    ("Functions", "Execution Time", 0.0000160),
    ("Content Delivery Network", "Standard Data Transfer", 0.081),
]
AZURE_REGIONS = ["eastus", "westus2", "westeurope", "centralindia"]

TEAMS = ["platform", "growth", "data", "payments", "search"]


def make_dates(n, start, days):
    """Random hourly timestamps across the date range."""
    offsets = RNG.integers(0, days * 24, size=n)
    return pd.to_datetime(start) + pd.to_timedelta(offsets, unit="h")


def spike_factor(ts, start, spike_day, is_compute):
    """x1.4 on compute rows after spike_day, otherwise 1.0."""
    day_idx = (ts - pd.to_datetime(start)).days.to_numpy()
    return np.where((day_idx >= spike_day) & is_compute, 1.4, 1.0)


def aws_chunk(n, start, days, spike_day, accounts):
    svc_idx = RNG.integers(0, len(AWS_SERVICES), size=n)
    svc = np.array(AWS_SERVICES, dtype=object)[svc_idx]
    ts = make_dates(n, start, days)
    usage = RNG.gamma(2.0, 5.0, size=n).round(4)
    rate = np.array([s[3] for s in svc])
    is_compute = np.array([s[0] == "AmazonEC2" for s in svc])
    cost = usage * rate * spike_factor(ts, start, spike_day, is_compute)
    cost = cost * RNG.normal(1.0, 0.03, size=n).clip(0.8, 1.2)
    return pd.DataFrame({
        "identity/LineItemId": RNG.integers(10**11, 10**12, size=n).astype(str),
        "bill/BillingPeriodStartDate": ts.to_period("M").to_timestamp(),
        "lineItem/UsageAccountId": RNG.choice(accounts, size=n),
        "lineItem/UsageStartDate": ts,
        "lineItem/UsageEndDate": ts + pd.Timedelta(hours=1),
        "lineItem/ProductCode": [s[0] for s in svc],
        "product/ProductName": [s[1] for s in svc],
        "lineItem/UsageType": [s[2] for s in svc],
        "lineItem/UsageAmount": usage,
        "lineItem/UnblendedRate": rate,
        "lineItem/UnblendedCost": cost.round(6),
        "lineItem/CurrencyCode": "USD",
        "product/region": RNG.choice(AWS_REGIONS, size=n),
        "resourceTags/user:team": RNG.choice(TEAMS, size=n),
    })


def azure_chunk(n, start, days, spike_day, subs):
    svc_idx = RNG.integers(0, len(AZURE_SERVICES), size=n)
    svc = np.array(AZURE_SERVICES, dtype=object)[svc_idx]
    ts = make_dates(n, start, days)
    qty = RNG.gamma(2.0, 5.0, size=n).round(4)
    rate = np.array([s[2] for s in svc])
    is_compute = np.array([s[0] == "Virtual Machines" for s in svc])
    cost = qty * rate * spike_factor(ts, start, spike_day, is_compute)
    cost = cost * RNG.normal(1.0, 0.03, size=n).clip(0.8, 1.2)
    sub = RNG.choice(subs, size=n)
    return pd.DataFrame({
        "SubscriptionId": sub,
        "Date": ts.normalize(),
        "UsageDateTime": ts,
        "MeterCategory": [s[0] for s in svc],
        "MeterSubCategory": [s[1] for s in svc],
        "ResourceId": [f"/subscriptions/{s}/resourceGroups/rg-{RNG.integers(1, 40)}"
                       for s in sub[:n]],
        "ResourceLocation": RNG.choice(AZURE_REGIONS, size=n),
        "Quantity": qty,
        "UnitPrice": rate,
        "CostInBillingCurrency": cost.round(6),
        "BillingCurrencyCode": "USD",
        "Tags": [f'{{"team": "{t}"}}' for t in RNG.choice(TEAMS, size=n)],
    })


def write_dataset(path, builder, total_rows, chunk_rows, **kwargs):
    writer, written = None, 0
    while written < total_rows:
        n = min(chunk_rows, total_rows - written)
        table = pa.Table.from_pandas(builder(n, **kwargs), preserve_index=False)
        if writer is None:
            writer = pq.ParquetWriter(path, table.schema, compression="snappy")
        writer.write_table(table)
        written += n
        print(f"  {os.path.basename(path)}: {written:,}/{total_rows:,} rows")
    writer.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--rows", type=int, default=5_000_000, help="rows per provider")
    p.add_argument("--chunk", type=int, default=500_000)
    p.add_argument("--out", default="data/raw")
    p.add_argument("--start", default="2026-06-01")
    p.add_argument("--days", type=int, default=150)
    p.add_argument("--spike-day", type=int, default=120,
                   help="day index after which compute cost jumps 40 percent")
    a = p.parse_args()

    os.makedirs(a.out, exist_ok=True)
    aws_accounts = [str(RNG.integers(10**11, 10**12)) for _ in range(8)]
    azure_subs = [f"{RNG.integers(10**7, 10**8)}-sub-{i}" for i in range(6)]

    print("Generating AWS CUR...")
    write_dataset(f"{a.out}/aws_cur.parquet", aws_chunk, a.rows, a.chunk,
                  start=a.start, days=a.days, spike_day=a.spike_day,
                  accounts=aws_accounts)
    print("Generating Azure billing...")
    write_dataset(f"{a.out}/azure_billing.parquet", azure_chunk, a.rows, a.chunk,
                  start=a.start, days=a.days, spike_day=a.spike_day,
                  subs=azure_subs)
    print("Done.")


if __name__ == "__main__":
    main()
