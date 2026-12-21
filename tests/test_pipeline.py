from pathlib import Path
import subprocess
import sys
import duckdb
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = REPO_ROOT / "finopsflow.duckdb"
DASHBOARD_PATH = REPO_ROOT / "dashboard" / "finopsflow_dashboard.html"

requires_db = pytest.mark.skipif(
    not DB_PATH.exists(),
    reason="finopsflow.duckdb not present; skipping DuckDB-backed checks",
)


@requires_db
def test_duckdb_tables_and_row_counts():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        tables = {row[0] for row in con.execute("SHOW TABLES").fetchall()}
        assert {"unit_economics", "cost_anomalies"}.issubset(tables)

        ue_count = con.execute("SELECT COUNT(*) FROM unit_economics").fetchone()[0]
        anom_count = con.execute("SELECT COUNT(*) FROM cost_anomalies").fetchone()[0]
        assert ue_count > 0
        assert anom_count == ue_count
    finally:
        con.close()


@requires_db
def test_unit_economics_and_anomaly_integrity():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        bad_costs = con.execute(
            """
            SELECT COUNT(*)
            FROM unit_economics
            WHERE daily_effective_cost IS NULL
               OR daily_effective_cost < 0
               OR cost_per_user IS NULL
               OR cost_per_user < 0
               OR cost_per_premium_user IS NULL
               OR cost_per_premium_user < 0
            """
        ).fetchone()[0]
        assert bad_costs == 0

        null_flags = con.execute(
            "SELECT COUNT(*) FROM cost_anomalies WHERE is_anomaly IS NULL"
        ).fetchone()[0]
        assert null_flags == 0
    finally:
        con.close()


@requires_db
def test_duckdb_table_schemas():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        unit_cols = {
            row[1] for row in con.execute("PRAGMA table_info('unit_economics')").fetchall()
        }
        anomaly_cols = {
            row[1] for row in con.execute("PRAGMA table_info('cost_anomalies')").fetchall()
        }

        assert {"cost_per_user", "cost_per_premium_user"}.issubset(unit_cols)
        assert {"is_anomaly"}.issubset(anomaly_cols)
    finally:
        con.close()


@requires_db
def test_unit_economics_no_duplicate_dates():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        cols = {
            row[1] for row in con.execute("PRAGMA table_info('unit_economics')").fetchall()
        }
        date_col = next(
            (c for c in ("usage_date", "date", "billing_date", "day") if c in cols),
            None,
        )
        assert date_col is not None, f"No recognized date column in unit_economics: {cols}"

        dup_count = con.execute(
            f"""
            SELECT COUNT(*)
            FROM (
                SELECT {date_col}
                FROM unit_economics
                GROUP BY {date_col}
                HAVING COUNT(*) > 1
            )
            """
        ).fetchone()[0]
        assert dup_count == 0
    finally:
        con.close()


def test_dashboard_html_exists_and_non_empty():
    assert DASHBOARD_PATH.exists(), "dashboard/finopsflow_dashboard.html should exist"
    assert DASHBOARD_PATH.stat().st_size > 1000


def test_cli_help_smoke():
    result = subprocess.run(
        [sys.executable, str(REPO_ROOT / "run_pipeline.py"), "--help"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "--skip-billing" in result.stdout
    assert "--open-dashboard" in result.stdout