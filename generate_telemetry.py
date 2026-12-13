from pathlib import Path
import duckdb
import numpy as np
import pandas as pd


def main() -> None:
    focus_path = Path("data/focus/focus_billing.parquet")
    out_path = Path("data/raw/user_telemetry.parquet")

    if not focus_path.exists():
        raise FileNotFoundError(
            f"Missing {focus_path}. Run `python finopsflow_pipeline.py normalize` first."
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect()
    dates_df = con.execute(
        f"""
        SELECT DISTINCT CAST(ChargePeriodStart AS DATE) AS date
        FROM read_parquet('{focus_path.as_posix()}')
        ORDER BY date;
        """
    ).df()
    con.close()

    dates_df["date"] = pd.to_datetime(dates_df["date"])
    rng = np.random.default_rng(42)
    n = len(dates_df)

    dates_df["free_users"] = rng.integers(8000, 15000, size=n).astype(int)
    dates_df["premium_users"] = rng.integers(1200, 2600, size=n).astype(int)

    dates_df.to_parquet(out_path, index=False)
    print(f"[OK] Wrote {n} daily telemetry rows to {out_path}")
    print(dates_df.head(5).to_string(index=False))


if __name__ == "__main__":
    main()