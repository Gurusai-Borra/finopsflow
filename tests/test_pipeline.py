from pathlib import Path
import duckdb


DB_PATH = Path("finopsflow.duckdb")
DASHBOARD_PATH = Path("dashboard/finopsflow_dashboard.html")


def test_duckdb_tables_and_row_counts():
    assert DB_PATH.exists(), "finopsflow.duckdb should exist"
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


def test_dashboard_html_exists_and_non_empty():
    assert DASHBOARD_PATH.exists(), "dashboard/finopsflow_dashboard.html should exist"
    assert DASHBOARD_PATH.stat().st_size > 1000