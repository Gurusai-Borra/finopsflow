from pathlib import Path
import duckdb


def main() -> None:
    focus_path = Path("data/focus/focus_billing.parquet")
    telemetry_path = Path("data/raw/user_telemetry.parquet")
    db_path = Path("finopsflow.duckdb")

    if not focus_path.exists():
        raise FileNotFoundError(
            f"Missing {focus_path}. Run `python finopsflow_pipeline.py normalize` first."
        )
    if not telemetry_path.exists():
        raise FileNotFoundError(
            f"Missing {telemetry_path}. Run `python generate_telemetry.py` first."
        )

    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))

    con.execute(
        f"""
        CREATE OR REPLACE TABLE unit_economics AS
        WITH daily_spend AS (
            SELECT
                CAST(ChargePeriodStart AS DATE) AS date,
                SUM(EffectiveCost) AS daily_effective_cost
            FROM read_parquet('{focus_path.as_posix()}')
            GROUP BY 1
        ),
        telemetry AS (
            SELECT
                CAST(date AS DATE) AS date,
                CAST(free_users AS BIGINT) AS free_users,
                CAST(premium_users AS BIGINT) AS premium_users
            FROM read_parquet('{telemetry_path.as_posix()}')
        )
        SELECT
            t.date,
            t.free_users,
            t.premium_users,
            (t.free_users + t.premium_users) AS total_users,
            ROUND(COALESCE(s.daily_effective_cost, 0.0), 4) AS daily_effective_cost,
            ROUND(
                COALESCE(s.daily_effective_cost, 0.0)
                / NULLIF(t.free_users + t.premium_users, 0),
                6
            ) AS cost_per_user,
            ROUND(
                (COALESCE(s.daily_effective_cost, 0.0) * 0.80)
                / NULLIF(t.premium_users, 0),
                6
            ) AS cost_per_premium_user
        FROM telemetry t
        LEFT JOIN daily_spend s
            ON t.date = s.date
        ORDER BY t.date;
        """
    )

    summary = con.execute(
        """
        SELECT
            COUNT(*) AS days_modeled,
            ROUND(SUM(daily_effective_cost), 2) AS total_cost,
            ROUND(AVG(cost_per_user), 6) AS avg_cost_per_user,
            ROUND(AVG(cost_per_premium_user), 6) AS avg_cost_per_premium_user
        FROM unit_economics;
        """
    ).fetchone()

    preview_df = con.execute(
        """
        SELECT
            date,
            free_users,
            premium_users,
            ROUND(daily_effective_cost, 2) AS daily_effective_cost,
            ROUND(cost_per_user, 4) AS cost_per_user,
            ROUND(cost_per_premium_user, 4) AS cost_per_premium_user
        FROM unit_economics
        ORDER BY date
        LIMIT 10;
        """
    ).df()

    con.close()

    print("[OK] Materialized table `unit_economics` in finopsflow.duckdb")
    print(
        f"Days: {summary[0]} | Total Cost: ${summary[1]:,.2f} | "
        f"Avg Cost/User: ${summary[2]:.6f} | Avg Cost/Premium User: ${summary[3]:.6f}"
    )
    print("\nFirst 10 days of `unit_economics`:")
    print(preview_df.to_string(index=False))


if __name__ == "__main__":
    main()