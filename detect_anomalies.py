from pathlib import Path
import duckdb
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest


def main() -> None:
    db_path = Path("finopsflow.duckdb")
    if not db_path.exists():
        raise FileNotFoundError(
            f"Missing {db_path}. Run `python build_unit_economics.py` first."
        )

    con = duckdb.connect(str(db_path))
    tables = [row[0] for row in con.execute("SHOW TABLES").fetchall()]
    if "unit_economics" not in tables:
        con.close()
        raise RuntimeError(
            "Table `unit_economics` not found in finopsflow.duckdb. Run `python build_unit_economics.py` first."
        )

    df = con.execute(
        """
        SELECT
            CAST(date AS DATE) AS date,
            free_users,
            premium_users,
            total_users,
            daily_effective_cost,
            cost_per_user,
            cost_per_premium_user
        FROM unit_economics
        ORDER BY date;
        """
    ).df()

    if df.empty:
        con.close()
        raise ValueError("Table `unit_economics` is empty; cannot run anomaly detection.")

    # Add rolling & day-over-day signals to catch sudden shifts as well as elevated levels
    df["cost_rolling_7d_mean"] = (
        df["daily_effective_cost"].rolling(window=7, min_periods=1).mean()
    )
    df["unit_cost_pct_change"] = (
        df["cost_per_user"].pct_change().replace([np.inf, -np.inf], np.nan).fillna(0.0)
    )

    feature_cols = [
        "daily_effective_cost",
        "cost_per_user",
        "cost_per_premium_user",
        "cost_rolling_7d_mean",
        "unit_cost_pct_change",
    ]
    X = df[feature_cols].fillna(0.0).to_numpy(dtype=float)

    model = IsolationForest(
        n_estimators=200,
        contamination=0.05,
        random_state=42,
    )
    preds = model.fit_predict(X)  # -1 = anomaly, 1 = normal
    # Higher anomaly_score = more anomalous
    scores = -model.score_samples(X)

    df["is_anomaly"] = preds == -1
    df["anomaly_score"] = np.round(scores, 6)
    df["cost_rolling_7d_mean"] = np.round(df["cost_rolling_7d_mean"], 4)
    df["unit_cost_pct_change"] = np.round(df["unit_cost_pct_change"], 4)

    out_cols = [
        "date",
        "free_users",
        "premium_users",
        "total_users",
        "daily_effective_cost",
        "cost_per_user",
        "cost_per_premium_user",
        "cost_rolling_7d_mean",
        "unit_cost_pct_change",
        "anomaly_score",
        "is_anomaly",
    ]
    result_df = df[out_cols].copy()
    result_df["date"] = pd.to_datetime(result_df["date"]).dt.date

    con.register("anomaly_df", result_df)
    con.execute("CREATE OR REPLACE TABLE cost_anomalies AS SELECT * FROM anomaly_df;")

    flagged_df = con.execute(
        """
        SELECT
            date,
            ROUND(daily_effective_cost, 2) AS daily_effective_cost,
            ROUND(cost_per_user, 4) AS cost_per_user,
            ROUND(cost_per_premium_user, 4) AS cost_per_premium_user,
            anomaly_score,
            is_anomaly
        FROM cost_anomalies
        WHERE is_anomaly = TRUE
        ORDER BY anomaly_score DESC, date;
        """
    ).df()

    total_days = len(result_df)
    flagged_count = int(result_df["is_anomaly"].sum())
    con.close()

    print(f"[OK] Wrote {total_days} rows to `cost_anomalies` in finopsflow.duckdb")
    print(f"Flagged anomaly days: {flagged_count} / {total_days} (contamination=0.05)")
    if not flagged_df.empty:
        print("\nFlagged anomalous days:")
        print(flagged_df.to_string(index=False))


if __name__ == "__main__":
    main()