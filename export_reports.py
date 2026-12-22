from __future__ import annotations

import csv
import json
from pathlib import Path
import duckdb

REPO_ROOT = Path(__file__).resolve().parent
DB_PATH = REPO_ROOT / "finopsflow.duckdb"
OUTPUT_DIR = REPO_ROOT / "output"


def _detect_date_column(con: duckdb.DuckDBPyConnection, table: str) -> str | None:
    cols = [row[1] for row in con.execute(f"PRAGMA table_info('{table}')").fetchall()]
    for candidate in ("usage_date", "date", "billing_date", "day"):
        if candidate in cols:
            return candidate
    return None


def export_reports(db_path: Path = DB_PATH, output_dir: Path = OUTPUT_DIR) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    summary_path = output_dir / "summary.json"
    anomalies_path = output_dir / "anomalies.csv"

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        ue_count, total_spend, avg_cpu, avg_cp_premium = con.execute(
            """
            SELECT
                COUNT(*),
                COALESCE(SUM(daily_effective_cost), 0),
                COALESCE(AVG(cost_per_user), 0),
                COALESCE(AVG(cost_per_premium_user), 0)
            FROM unit_economics
            """
        ).fetchone()

        anomaly_count = con.execute(
            "SELECT COUNT(*) FROM cost_anomalies WHERE is_anomaly = TRUE"
        ).fetchone()[0]

        date_col = _detect_date_column(con, "unit_economics")
        date_range = {"start": None, "end": None}
        if date_col:
            min_d, max_d = con.execute(
                f"SELECT MIN({date_col}), MAX({date_col}) FROM unit_economics"
            ).fetchone()
            date_range = {
                "column": date_col,
                "start": str(min_d) if min_d is not None else None,
                "end": str(max_d) if max_d is not None else None,
            }

        anomaly_rows = con.execute(
            """
            SELECT *
            FROM cost_anomalies
            WHERE is_anomaly = TRUE
            """
        ).fetchall()
        anomaly_cols = [desc[0] for desc in con.description]

        with anomalies_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(anomaly_cols)
            writer.writerows(anomaly_rows)

        summary = {
            "unit_economics_rows": int(ue_count),
            "flagged_anomaly_days": int(anomaly_count),
            "total_effective_cost": round(float(total_spend), 4),
            "avg_cost_per_user": round(float(avg_cpu), 6),
            "avg_cost_per_premium_user": round(float(avg_cp_premium), 6),
            "date_range": date_range,
            "artifacts": {
                "summary_json": str(summary_path.relative_to(REPO_ROOT)),
                "anomalies_csv": str(anomalies_path.relative_to(REPO_ROOT)),
            },
        }
        summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    finally:
        con.close()

    return summary_path, anomalies_path


if __name__ == "__main__":
    s_path, a_path = export_reports()
    print(f"Wrote {s_path} and {a_path}")