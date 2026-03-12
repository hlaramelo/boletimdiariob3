"""DuckDB database connection and schema management."""

import logging
from pathlib import Path

import duckdb

from b3bdi.config import settings

logger = logging.getLogger(__name__)

SCHEMA_SQL = """
-- Securities lending open positions
CREATE TABLE IF NOT EXISTS lending_positions (
    trade_date       DATE NOT NULL,
    ticker           VARCHAR NOT NULL,
    num_contracts    INTEGER,
    quantity         BIGINT,
    financial_volume DOUBLE,
    avg_rate_lender  DOUBLE,
    avg_rate_borrower DOUBLE,
    PRIMARY KEY (trade_date, ticker)
);

-- Registered lending transactions
CREATE TABLE IF NOT EXISTS lending_registered (
    trade_date       DATE NOT NULL,
    ticker           VARCHAR NOT NULL,
    contracts_new    INTEGER,
    quantity_new     BIGINT,
    volume_new       DOUBLE,
    avg_rate_new     DOUBLE,
    PRIMARY KEY (trade_date, ticker)
);

-- Daily equity quotes
CREATE TABLE IF NOT EXISTS equity_quotes (
    trade_date  DATE NOT NULL,
    ticker      VARCHAR NOT NULL,
    company     VARCHAR,
    open_price  DOUBLE,
    low_price   DOUBLE,
    high_price  DOUBLE,
    avg_price   DOUBLE,
    close_price DOUBLE,
    change_pct  DOUBLE,
    volume      BIGINT,
    num_trades  INTEGER,
    PRIMARY KEY (trade_date, ticker)
);

-- Index composition snapshots
CREATE TABLE IF NOT EXISTS index_composition (
    reference_date   DATE NOT NULL,
    index_code       VARCHAR NOT NULL,
    ticker           VARCHAR NOT NULL,
    company_name     VARCHAR,
    theoretical_qty  BIGINT,
    weight_pct       DOUBLE,
    PRIMARY KEY (reference_date, index_code, ticker)
);

-- Options open interest
CREATE TABLE IF NOT EXISTS options_open_interest (
    trade_date    DATE NOT NULL,
    underlying    VARCHAR NOT NULL,
    option_type   VARCHAR NOT NULL,
    strike_price  DOUBLE,
    expiry_date   DATE,
    open_interest BIGINT,
    volume        BIGINT,
    PRIMARY KEY (trade_date, underlying, option_type, strike_price, expiry_date)
);

-- Pipeline execution log
CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id       VARCHAR PRIMARY KEY,
    run_date     DATE,
    started_at   TIMESTAMP,
    completed_at TIMESTAMP,
    status       VARCHAR,
    chapters_ok  VARCHAR[],
    errors       VARCHAR[]
);
"""


class Database:
    """DuckDB database manager."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or settings.db_path

    def connect(self) -> duckdb.DuckDBPyConnection:
        """Create a new database connection."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        return duckdb.connect(str(self.db_path))

    def initialize(self) -> None:
        """Create all tables if they don't exist."""
        con = self.connect()
        try:
            con.execute(SCHEMA_SQL)
            logger.info("Database schema initialized at %s", self.db_path)
        finally:
            con.close()

    def query(self, sql: str) -> duckdb.DuckDBPyRelation:
        """Execute a read query and return the result."""
        con = self.connect()
        return con.sql(sql)

    def execute(self, sql: str) -> None:
        """Execute a write statement."""
        con = self.connect()
        try:
            con.execute(sql)
        finally:
            con.close()
