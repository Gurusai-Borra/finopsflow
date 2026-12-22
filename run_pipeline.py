import argparse
from pathlib import Path
import subprocess
import sys
import time
import webbrowser
import duckdb

from export_reports import export_reports


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the FinOpsFlow cloud cost intelligence pipeline and DuckDB checks."
    )
    parser.add_argument(
        "--skip-billing",
        action="store_true",
        help="Skip raw billing generation and FOCUS 1.0 normalization.",
    )
    parser.add_argument(
        "--open-dashboard",
        action="store_true",
        help="Open dashboard/finopsflow_dashboard.html in the default browser after completion.",
    )
    return parser.parse_args()


def run_step(label: str, args: list[str]) -> float:
    print(f"\n--- Running: {label} ---")
    start = time.perf_counter()
    result = subprocess.run([sys.executable, *args], check=False)
    elapsed = time.perf_counter() - start
    if result.returncode != 0:
        raise RuntimeError(
            f"Step '{label}' failed with exit code {result.returncode} after {elapsed:.2f}s."
        )
    print(f"[OK] {label} completed in {elapsed:.2f}s")
    return elapsed


def validate_duckdb(db_path: Path) -> dict[str, object]:
    if not db_path.exists():
        raise FileNotFoundError(f"Expected DuckDB database at {db_path}, but it does not exist.")

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        tables = {row[0] for row in con.execute("SHOW TABLES").fetchall()}
        required = {"unit_economics", "cost_anomalies"}
        missing = required - tables
        if missing:
            raise RuntimeError(f"Missing required tables in finopsflow.duckdb: {sorted(missing)}")

        ue_stats = con.execute(
            """
            SELECT
                COUNT(*) AS row_count,
                COUNT(*) FILTER (
                    WHERE daily_effective_cost IS NULL
                       OR daily_effective_cost < 0
                       OR cost_per_user IS NULL
                       OR cost_per_user < 0
                ) AS bad_rows,
                ROUND(COALESCE(SUM(daily_effective_cost), 0.0), 2) AS total_spend
            FROM unit_economics;
            """
        ).fetchone()

        anom_stats = con.execute(
            """
            SELECT
                COUNT(*) AS total_rows,
                COUNT(*) FILTER (WHERE is_anomaly IS NULL) AS null_flags,
                COUNT(*) FILTER (WHERE is_anomaly = TRUE) AS anomaly_days
            FROM cost_anomalies;
            """
        ).fetchone()
    finally:
        con.close()

    ue_rows, ue_bad_rows, total_spend = ue_stats
    anom_rows, anom_null_flags, anomaly_days = anom_stats

    if ue_rows == 0:
        raise AssertionError("Validation failed: `unit_economics` has 0 rows.")
    if ue_bad_rows > 0:
        raise AssertionError(
            f"Validation failed: `unit_economics` has {ue_bad_rows} null or negative cost/unit-cost rows."
        )
    if anom_rows != ue_rows:
        raise AssertionError(
            f"Validation failed: `cost_anomalies` row count ({anom_rows}) != `unit_economics` ({ue_rows})."
        )
    if anom_null_flags > 0:
        raise AssertionError(f"Validation failed: `cost_anomalies` has {anom_null_flags} null `is_anomaly` flags.")

    return {
        "unit_economics_rows": int(ue_rows),
        "total_spend": float(total_spend),
        "anomaly_days": int(anomaly_days),
        "total_anomaly_rows": int(anom_rows),
    }


def main() -> None:
    args = parse_args()
    pipeline_start = time.perf_counter()

    billing_steps = [
        ("Generate Raw Billing", ["generate_billing.py"]),
        ("FOCUS 1.0 Normalization", ["finopsflow_pipeline.py", "normalize"]),
    ]
    downstream_steps = [
        ("Generate User Telemetry", ["generate_telemetry.py"]),
        ("Build Unit Economics", ["build_unit_economics.py"]),
        ("Detect Cost Anomalies", ["detect_anomalies.py"]),
        ("Build Plotly Dashboard", ["dashboard/build_dashboard.py"]),
    ]
    steps = downstream_steps if args.skip_billing else billing_steps + downstream_steps

    timings: list[tuple[str, float]] = []
    for label, cmd_args in steps:
        elapsed = run_step(label, cmd_args)
        timings.append((label, elapsed))

    print("\n--- Running: DuckDB Data Quality Checks ---")
    metrics = validate_duckdb(Path("finopsflow.duckdb"))
    total_elapsed = time.perf_counter() - pipeline_start

    print("\n=== Pipeline Summary ===")
    for label, elapsed in timings:
        print(f"  {label:<26} {elapsed:6.2f}s")
    print(f"  {'Total Pipeline Runtime':<26} {total_elapsed:6.2f}s")
    print(f"  {'Unit Economics Rows':<26} {metrics['unit_economics_rows']}")
    print(f"  {'Total Effective Cost':<26} ${metrics['total_spend']:,.2f}")
    print(f"  {'Flagged Anomaly Days':<26} {metrics['anomaly_days']} / {metrics['total_anomaly_rows']}")
    print("[OK] All pipeline stages and DuckDB validations passed.")

    summary_path, anomalies_path = export_reports()
    print(f"Exported reports: {summary_path}, {anomalies_path}")

    if args.open_dashboard:
        dashboard_path = Path("dashboard/finopsflow_dashboard.html").resolve()
        print(f"Opening dashboard: {dashboard_path}")
        webbrowser.open(dashboard_path.as_uri())


if __name__ == "__main__":
    main()