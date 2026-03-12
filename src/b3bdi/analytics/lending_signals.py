"""Securities lending analytics — short interest signals and rate analysis."""

import polars as pl

from b3bdi.storage.repository import Repository


class LendingSignals:
    """Compute lending-derived trading signals."""

    def __init__(self, repo: Repository | None = None) -> None:
        self.repo = repo or Repository()

    def daily_changes(self, lookback_days: int = 5) -> pl.DataFrame:
        """Compute day-over-day changes in lending positions.

        Returns a DataFrame with:
        - ticker, trade_date
        - quantity, prev_quantity
        - delta_quantity, delta_pct (percentage change)
        - avg_rate_borrower, rate_change
        """
        df = self.repo.query_sql(f"""
            WITH ranked AS (
                SELECT *,
                    LAG(quantity) OVER (PARTITION BY ticker ORDER BY trade_date) AS prev_quantity,
                    LAG(avg_rate_borrower) OVER (PARTITION BY ticker ORDER BY trade_date) AS prev_rate
                FROM lending_positions
                WHERE trade_date >= current_date - INTERVAL '{lookback_days} days'
            )
            SELECT
                trade_date,
                ticker,
                quantity,
                prev_quantity,
                quantity - prev_quantity AS delta_quantity,
                CASE WHEN prev_quantity > 0
                     THEN ROUND(100.0 * (quantity - prev_quantity) / prev_quantity, 2)
                     ELSE NULL END AS delta_pct,
                avg_rate_borrower,
                avg_rate_borrower - prev_rate AS rate_change
            FROM ranked
            WHERE prev_quantity IS NOT NULL
            ORDER BY ABS(quantity - prev_quantity) DESC
        """)
        return df

    def top_shorted(self, n: int = 20) -> pl.DataFrame:
        """Get the top N most shorted stocks by quantity on the latest date."""
        return self.repo.query_sql(f"""
            SELECT ticker, trade_date, quantity, financial_volume,
                   avg_rate_lender, avg_rate_borrower
            FROM lending_positions
            WHERE trade_date = (SELECT MAX(trade_date) FROM lending_positions)
            ORDER BY quantity DESC
            LIMIT {n}
        """)

    def rate_spikes(self, std_threshold: float = 2.0, window_days: int = 20) -> pl.DataFrame:
        """Detect tickers where borrower rate exceeds N standard deviations above rolling mean."""
        return self.repo.query_sql(f"""
            WITH stats AS (
                SELECT
                    ticker,
                    trade_date,
                    avg_rate_borrower,
                    AVG(avg_rate_borrower) OVER (
                        PARTITION BY ticker
                        ORDER BY trade_date
                        ROWS BETWEEN {window_days} PRECEDING AND 1 PRECEDING
                    ) AS rolling_avg,
                    STDDEV(avg_rate_borrower) OVER (
                        PARTITION BY ticker
                        ORDER BY trade_date
                        ROWS BETWEEN {window_days} PRECEDING AND 1 PRECEDING
                    ) AS rolling_std
                FROM lending_positions
            )
            SELECT
                ticker, trade_date, avg_rate_borrower,
                rolling_avg, rolling_std,
                (avg_rate_borrower - rolling_avg) / NULLIF(rolling_std, 0) AS z_score
            FROM stats
            WHERE trade_date = (SELECT MAX(trade_date) FROM lending_positions)
              AND rolling_std > 0
              AND (avg_rate_borrower - rolling_avg) / rolling_std > {std_threshold}
            ORDER BY z_score DESC
        """)
