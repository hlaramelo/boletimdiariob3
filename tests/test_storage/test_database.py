"""Tests for DuckDB storage layer."""

from datetime import date
from pathlib import Path

import polars as pl
import pytest

from b3bdi.storage.database import Database
from b3bdi.storage.repository import Repository


@pytest.fixture
def db(tmp_path: Path) -> Database:
    db = Database(db_path=tmp_path / "test.duckdb")
    db.initialize()
    return db


@pytest.fixture
def repo(db: Database) -> Repository:
    return Repository(db)


class TestDatabase:
    def test_initialize_creates_tables(self, db: Database):
        con = db.connect()
        tables = con.sql("SHOW TABLES").fetchall()
        table_names = [t[0] for t in tables]
        con.close()
        assert "lending_positions" in table_names
        assert "equity_quotes" in table_names
        assert "pipeline_runs" in table_names

    def test_double_initialize_is_safe(self, db: Database):
        db.initialize()  # Should not raise


class TestRepository:
    def test_upsert_lending(self, repo: Repository):
        df = pl.DataFrame({
            "trade_date": [date(2026, 3, 10), date(2026, 3, 10)],
            "ticker": ["PETR4", "VALE3"],
            "num_contracts": [100, 200],
            "quantity": [1_000_000, 2_000_000],
            "financial_volume": [50_000_000.0, 120_000_000.0],
            "avg_rate_lender": [3.5, 2.8],
            "avg_rate_borrower": [4.25, 3.6],
        })
        count = repo.upsert_lending_positions(df)
        assert count == 2

    def test_upsert_replaces_existing(self, repo: Repository):
        df1 = pl.DataFrame({
            "trade_date": [date(2026, 3, 10)],
            "ticker": ["PETR4"],
            "quantity": [1_000_000],
        })
        df2 = pl.DataFrame({
            "trade_date": [date(2026, 3, 10)],
            "ticker": ["PETR4"],
            "quantity": [1_500_000],
        })
        repo.upsert_lending_positions(df1)
        repo.upsert_lending_positions(df2)

        result = repo.query_lending(ticker="PETR4")
        assert len(result) == 1
        assert result["quantity"][0] == 1_500_000

    def test_query_lending_by_ticker(self, repo: Repository):
        df = pl.DataFrame({
            "trade_date": [date(2026, 3, 10), date(2026, 3, 10)],
            "ticker": ["PETR4", "VALE3"],
            "quantity": [1_000_000, 2_000_000],
        })
        repo.upsert_lending_positions(df)

        result = repo.query_lending(ticker="PETR4")
        assert len(result) == 1
        assert result["ticker"][0] == "PETR4"

    def test_upsert_equity_quotes(self, repo: Repository):
        df = pl.DataFrame({
            "trade_date": [date(2026, 3, 10)],
            "ticker": ["PETR4"],
            "close_price": [38.50],
            "volume": [50_000_000],
        })
        count = repo.upsert_equity_quotes(df)
        assert count == 1

    def test_query_sql(self, repo: Repository):
        df = pl.DataFrame({
            "trade_date": [date(2026, 3, 10)],
            "ticker": ["PETR4"],
            "quantity": [1_000_000],
        })
        repo.upsert_lending_positions(df)
        result = repo.query_sql("SELECT COUNT(*) as cnt FROM lending_positions")
        assert result["cnt"][0] == 1

    def test_empty_upsert(self, repo: Repository):
        df = pl.DataFrame(schema={
            "trade_date": pl.Date,
            "ticker": pl.Utf8,
            "quantity": pl.Int64,
        })
        count = repo.upsert_lending_positions(df)
        assert count == 0
