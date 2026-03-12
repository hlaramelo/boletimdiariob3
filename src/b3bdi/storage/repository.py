"""Data access layer for inserting and querying BDI data."""

import logging
from datetime import date
from pathlib import Path

import polars as pl

from b3bdi.config import settings
from b3bdi.storage.database import Database

logger = logging.getLogger(__name__)


class Repository:
    """CRUD operations for BDI data in DuckDB."""

    def __init__(self, db: Database | None = None) -> None:
        self.db = db or Database()

    def upsert_lending_positions(self, df: pl.DataFrame) -> int:
        """Insert or update lending position data.

        Returns the number of rows affected.
        """
        if df.is_empty():
            return 0

        required = ["trade_date", "ticker"]
        for col in required:
            if col not in df.columns:
                raise ValueError(f"Missing required column: {col}")

        # Select only the columns that match our schema
        schema_cols = [
            "trade_date", "ticker", "num_contracts", "quantity",
            "financial_volume", "avg_rate_lender", "avg_rate_borrower",
        ]
        available = [c for c in schema_cols if c in df.columns]
        df_insert = df.select(available)

        # Also save as Parquet
        self._save_parquet(df_insert, "lending_positions")

        con = self.db.connect()
        try:
            con.execute("DELETE FROM lending_positions WHERE trade_date IN (SELECT DISTINCT trade_date FROM df_insert)")
            cols = ", ".join(available)
            con.execute(f"INSERT INTO lending_positions ({cols}) SELECT * FROM df_insert")
            count = len(df_insert)
            logger.info("Upserted %d lending position rows", count)
            return count
        finally:
            con.close()

    def upsert_equity_quotes(self, df: pl.DataFrame) -> int:
        """Insert or update equity quote data."""
        if df.is_empty():
            return 0

        schema_cols = [
            "trade_date", "ticker", "company", "open_price", "low_price",
            "high_price", "avg_price", "close_price", "change_pct",
            "volume", "num_trades",
        ]
        available = [c for c in schema_cols if c in df.columns]
        df_insert = df.select(available)

        self._save_parquet(df_insert, "equity_quotes")

        con = self.db.connect()
        try:
            con.execute("DELETE FROM equity_quotes WHERE trade_date IN (SELECT DISTINCT trade_date FROM df_insert)")
            cols = ", ".join(available)
            con.execute(f"INSERT INTO equity_quotes ({cols}) SELECT * FROM df_insert")
            count = len(df_insert)
            logger.info("Upserted %d equity quote rows", count)
            return count
        finally:
            con.close()

    def query_lending(
        self, ticker: str | None = None, start_date: date | None = None, end_date: date | None = None
    ) -> pl.DataFrame:
        """Query lending positions with optional filters."""
        conditions = []
        if ticker:
            conditions.append(f"ticker = '{ticker}'")
        if start_date:
            conditions.append(f"trade_date >= '{start_date}'")
        if end_date:
            conditions.append(f"trade_date <= '{end_date}'")

        where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
        sql = f"SELECT * FROM lending_positions{where} ORDER BY trade_date DESC, quantity DESC"

        con = self.db.connect()
        try:
            result = con.sql(sql)
            return result.pl()
        finally:
            con.close()

    def query_equities(
        self, ticker: str | None = None, trade_date: date | None = None
    ) -> pl.DataFrame:
        """Query equity quotes."""
        conditions = []
        if ticker:
            conditions.append(f"ticker = '{ticker}'")
        if trade_date:
            conditions.append(f"trade_date = '{trade_date}'")

        where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
        sql = f"SELECT * FROM equity_quotes{where} ORDER BY trade_date DESC, volume DESC"

        con = self.db.connect()
        try:
            return con.sql(sql).pl()
        finally:
            con.close()

    def query_sql(self, sql: str) -> pl.DataFrame:
        """Execute arbitrary SQL and return as Polars DataFrame."""
        con = self.db.connect()
        try:
            return con.sql(sql).pl()
        finally:
            con.close()

    def log_pipeline_run(
        self,
        run_id: str,
        run_date: date,
        started_at: str,
        completed_at: str,
        status: str,
        chapters_ok: list[str],
        errors: list[str],
    ) -> None:
        """Log a pipeline execution."""
        con = self.db.connect()
        try:
            con.execute(
                """INSERT OR REPLACE INTO pipeline_runs
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                [run_id, run_date, started_at, completed_at, status, chapters_ok, errors],
            )
        finally:
            con.close()

    def _save_parquet(self, df: pl.DataFrame, table_name: str) -> None:
        """Save DataFrame as date-partitioned Parquet file."""
        if "trade_date" not in df.columns:
            return

        parquet_dir = settings.parquet_dir / table_name
        parquet_dir.mkdir(parents=True, exist_ok=True)

        # Group by trade_date and save separate files
        dates = df["trade_date"].unique().to_list()
        for d in dates:
            date_df = df.filter(pl.col("trade_date") == d)
            date_str = str(d)
            path = parquet_dir / f"{date_str}.parquet"
            date_df.write_parquet(path)
            logger.debug("Saved %d rows to %s", len(date_df), path)
