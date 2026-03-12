"""Pydantic data models for validation at ingestion boundaries."""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class LendingPosition(BaseModel):
    trade_date: date
    ticker: str
    num_contracts: int | None = None
    quantity: int | None = None
    financial_volume: float | None = None
    avg_rate_lender: float | None = None
    avg_rate_borrower: float | None = None


class LendingRegistered(BaseModel):
    trade_date: date
    ticker: str
    contracts_new: int | None = None
    quantity_new: int | None = None
    volume_new: float | None = None
    avg_rate_new: float | None = None


class EquityQuote(BaseModel):
    trade_date: date
    ticker: str
    company: str | None = None
    open_price: float | None = None
    low_price: float | None = None
    high_price: float | None = None
    avg_price: float | None = None
    close_price: float | None = None
    change_pct: float | None = None
    volume: int | None = None
    num_trades: int | None = None


class IndexConstituent(BaseModel):
    reference_date: date
    index_code: str
    ticker: str
    company_name: str | None = None
    theoretical_qty: int | None = None
    weight_pct: float | None = None


class OptionsPosition(BaseModel):
    trade_date: date
    underlying: str
    option_type: Literal["CALL", "PUT"]
    strike_price: float | None = None
    expiry_date: date | None = None
    open_interest: int | None = None
    volume: int | None = None
