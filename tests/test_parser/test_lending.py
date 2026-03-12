"""Tests for the securities lending parser."""

import tempfile
from datetime import date
from pathlib import Path

import polars as pl
import pytest

from b3bdi.parser.lending import LendingParser


@pytest.fixture
def parser():
    return LendingParser()


@pytest.fixture
def sample_csv(tmp_path: Path) -> Path:
    """Create a sample lending CSV file mimicking B3 format."""
    csv_content = (
        "Data;CodigoInstrumento;QtdContratos;QtdAtivos;VolumeFinanceiro;"
        "TaxaMediaDoador;TaxaMediaTomador\n"
        "2026-03-10;PETR4;150;1500000;45000000,50;3,50;4,25\n"
        "2026-03-10;VALE3;200;2000000;120000000,00;2,80;3,60\n"
        "2026-03-10;ITUB4;100;800000;25000000,75;4,10;5,00\n"
        "2026-03-10;BBDC4;75;500000;15000000,00;3,20;4,00\n"
    )
    path = tmp_path / "BDI_05_20260310.csv"
    path.write_text(csv_content, encoding="utf-8")
    return path


@pytest.fixture
def sample_csv_latin1(tmp_path: Path) -> Path:
    """Create a sample CSV with Latin-1 encoding and comma-separated decimals."""
    csv_content = (
        "Data;CodInstrumento;QtdContratos;Quantidade;VolumeFinanceiro;"
        "TaxaMediaDoador;TaxaMediaTomador\n"
        "10/03/2026;MGLU3;50;300.000;5.000.000,00;8,50;12,30\n"
        "10/03/2026;VIIA3;30;200.000;2.000.000,00;15,00;22,50\n"
    )
    path = tmp_path / "BDI_05_20260310_latin1.csv"
    path.write_text(csv_content, encoding="latin-1")
    return path


class TestLendingParser:
    def test_parse_csv_basic(self, parser: LendingParser, sample_csv: Path):
        df = parser.parse(sample_csv)
        assert len(df) == 4
        assert "ticker" in df.columns
        assert "financial_volume" in df.columns

    def test_parse_csv_tickers(self, parser: LendingParser, sample_csv: Path):
        df = parser.parse(sample_csv)
        tickers = df["ticker"].to_list()
        assert "PETR4" in tickers
        assert "VALE3" in tickers
        assert "ITUB4" in tickers
        assert "BBDC4" in tickers

    def test_parse_csv_numeric_values(self, parser: LendingParser, sample_csv: Path):
        df = parser.parse(sample_csv)
        petr = df.filter(pl.col("ticker") == "PETR4")
        assert len(petr) == 1
        # Check that Brazilian decimal format was parsed correctly
        vol = petr["financial_volume"][0]
        assert vol is not None
        assert vol > 40_000_000

    def test_parse_csv_latin1(self, parser: LendingParser, sample_csv_latin1: Path):
        df = parser.parse(sample_csv_latin1)
        assert len(df) >= 2
        assert "ticker" in df.columns

    def test_parse_with_trade_date_override(self, parser: LendingParser, sample_csv: Path):
        override_date = date(2026, 3, 11)
        df = parser.parse(sample_csv, trade_date=override_date)
        assert len(df) == 4

    def test_parse_empty_tickers_filtered(self, parser: LendingParser, tmp_path: Path):
        csv_content = (
            "Data;CodigoInstrumento;QtdContratos;QtdAtivos\n"
            "2026-03-10;PETR4;100;1000\n"
            "2026-03-10;;50;500\n"
            "2026-03-10;  ;25;250\n"
        )
        path = tmp_path / "test.csv"
        path.write_text(csv_content)
        df = parser.parse(path)
        # Empty and whitespace-only tickers should be filtered out
        assert len(df) == 1
        assert df["ticker"][0] == "PETR4"

    def test_unsupported_format(self, parser: LendingParser, tmp_path: Path):
        path = tmp_path / "test.xlsx"
        path.write_text("data")
        with pytest.raises(ValueError, match="Unsupported"):
            parser.parse(path)
