from pathlib import Path
import duckdb
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots


def main() -> None:
    db_path = Path("finopsflow.duckdb")
    focus_path = Path("data/focus/focus_billing.parquet")
    out_html = Path("dashboard/finopsflow_dashboard.html")

    if not db_path.exists():
        raise FileNotFoundError(
            f"Missing {db_path}. Run `build_unit_economics.py` and `detect_anomalies.py` first."
        )

    con = duckdb.connect(str(db_path), read_only=True)
    tables = [row[0] for row in con.execute("SHOW TABLES").fetchall()]
    if "unit_economics" not in tables or "cost_anomalies" not in tables:
        con.close()
        raise RuntimeError(
            "Expected `unit_economics` and `cost_anomalies` tables in finopsflow.duckdb."
        )

    anom_df = con.execute(
        """
        SELECT
            CAST(date AS DATE) AS date,
            daily_effective_cost,
            cost_per_user,
            cost_per_premium_user,
            anomaly_score,
            CAST(is_anomaly AS BOOLEAN) AS is_anomaly
        FROM cost_anomalies
        ORDER BY date;
        """
    ).df()

    if focus_path.exists():
        spend_cat_df = con.execute(
            f"""
            SELECT
                ProviderName,
                ServiceCategory,
                ROUND(SUM(EffectiveCost), 2) AS effective_cost
            FROM read_parquet('{focus_path.as_posix()}')
            GROUP BY ProviderName, ServiceCategory
            ORDER BY effective_cost DESC;
            """
        ).df()
    else:
        spend_cat_df = pd.DataFrame(columns=["ProviderName", "ServiceCategory", "effective_cost"])

    con.close()

    anom_df["date"] = pd.to_datetime(anom_df["date"])
    flagged = anom_df[anom_df["is_anomaly"] == True]

    fig = make_subplots(
        rows=3,
        cols=1,
        shared_xaxes=False,
        vertical_spacing=0.1,
        subplot_titles=(
            "Daily Effective Cost & Flagged Anomaly Days",
            "Daily Unit Economics: Cost per User vs. Cost per Premium User ($)",
            "Spend by Provider & ServiceCategory",
        ),
        specs=[[{"type": "xy"}], [{"type": "xy"}], [{"type": "bar"}]],
    )

    # Panel 1: Daily spend + anomaly markers
    fig.add_trace(
        go.Scatter(
            x=anom_df["date"],
            y=anom_df["daily_effective_cost"],
            mode="lines",
            name="Daily Effective Cost ($)",
            line=dict(color="#1f77b4", width=2),
        ),
        row=1,
        col=1,
    )
    if not flagged.empty:
        fig.add_trace(
            go.Scatter(
                x=flagged["date"],
                y=flagged["daily_effective_cost"],
                mode="markers",
                name="Flagged Anomaly",
                marker=dict(color="#d62728", size=9, symbol="diamond"),
                customdata=flagged[["anomaly_score", "cost_per_user"]],
                hovertemplate=(
                    "<b>%{x|%Y-%m-%d}</b><br>"
                    "Daily Cost: $%{y:.2f}<br>"
                    "Anomaly Score: %{customdata[0]:.6f}<br>"
                    "Cost/User: $%{customdata[1]:.4f}<extra></extra>"
                ),
            ),
            row=1,
            col=1,
        )

    # Panel 2: Unit costs
    fig.add_trace(
        go.Scatter(
            x=anom_df["date"],
            y=anom_df["cost_per_user"],
            mode="lines",
            name="Cost / User ($)",
            line=dict(color="#2ca02c", width=2),
        ),
        row=2,
        col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=anom_df["date"],
            y=anom_df["cost_per_premium_user"],
            mode="lines",
            name="Cost / Premium User ($)",
            line=dict(color="#ff7f0e", width=2),
        ),
        row=2,
        col=1,
    )

    # Panel 3: Provider x ServiceCategory spend
    if not spend_cat_df.empty:
        for provider, grp in spend_cat_df.groupby("ProviderName"):
            fig.add_trace(
                go.Bar(
                    x=grp["ServiceCategory"],
                    y=grp["effective_cost"],
                    name=f"{provider} Spend ($)",
                ),
                row=3,
                col=1,
            )

    fig.update_layout(
        title="FinOpsFlow — Cloud Spend, Unit Economics & Anomaly Report",
        height=980,
        hovermode="closest",
        template="plotly_white",
    )
    fig.update_yaxes(title_text="USD ($)", row=1, col=1)
    fig.update_yaxes(title_text="USD / User", row=2, col=1)
    fig.update_yaxes(title_text="USD ($)", row=3, col=1)

    out_html.parent.mkdir(parents=True, exist_ok=True)
    fig.write_html(str(out_html), include_plotlyjs="cdn")
    print(f"[OK] Generated interactive dashboard at: {out_html}")


if __name__ == "__main__":
    main()