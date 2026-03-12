"""Parser for B3 securities lending data (BDI Chapter 05 - Clearing).

Handles two types of lending tables:
1. Open Positions (Posições em Aberto de Empréstimo)
2. Registered Loans (Empréstimos Registrados)
"""

import logging
from datetime import date, datetime
from pathlib import Path

import polars as pl

logger = logging.getLogger(__name__)

# Expected column patterns for securities lending CSV files.
# B3 may use Portuguese headers; we normalize to English.
POSITIONS_COLUMN_MAP = {
    "Data": "trade_date",
    "DtReferencia": "trade_date",
    "Dt Referencia": "trade_date",
    "CodigoInstrumento": "ticker",
    "Codigo Instrumento": "ticker",
    "CodInstrumento": "ticker",
    "Cod Instrumento": "ticker",
    "TipoMercado": "market_type",
    "Tipo Mercado": "market_type",
    "QtdContratos": "num_contracts",
    "Qtd Contratos": "num_contracts",
    "QtdAtivos": "quantity",
    "Qtd Ativos": "quantity",
    "Quantidade": "quantity",
    "VolumeFinanceiro": "financial_volume",
    "Volume Financeiro": "financial_volume",
    "VolFinanceiro": "financial_volume",
    "TaxaMediaDoador": "avg_rate_lender",
    "Taxa Media Doador": "avg_rate_lender",
    "TxMediaDoador": "avg_rate_lender",
    "TaxaMediaTomador": "avg_rate_borrower",
    "Taxa Media Tomador": "avg_rate_borrower",
    "TxMediaTomador": "avg_rate_borrower",
    "SaldoDoador": "balance_lender",
    "Saldo Doador": "balance_lender",
    "SaldoTomador": "balance_borrower",
    "Saldo Tomador": "balance_borrower",
}

REGISTERED_COLUMN_MAP = {
    "Data": "trade_date",
    "DtReferencia": "trade_date",
    "CodigoInstrumento": "ticker",
    "CodInstrumento": "ticker",
    "QtdContratosNovos": "contracts_new",
    "QtdAtivosNovos": "quantity_new",
    "VolumeFinanceiroNovo": "volume_new",
    "TaxaMediaNova": "avg_rate_new",
}


class LendingParser:
    """Parse securities lending data from BDI Chapter 05."""

    def parse(self, file_path: Path, trade_date: date | None = None) -> pl.DataFrame:
        """Parse a lending CSV or PDF file.

        Args:
            file_path: Path to the BDI Chapter 05 file.
            trade_date: Override trade date (useful if not present in file).

        Returns:
            Polars DataFrame with normalized lending position data.
        """
        suffix = file_path.suffix.lower()
        if suffix == ".csv":
            return self._parse_csv(file_path, trade_date)
        elif suffix == ".pdf":
            return self._parse_pdf(file_path, trade_date)
        else:
            raise ValueError(f"Unsupported file format: {suffix}")

    def _parse_csv(self, file_path: Path, trade_date: date | None = None) -> pl.DataFrame:
        """Parse lending data from CSV format."""
        # Try different separators and encodings common in B3 files
        for separator in [";", ",", "\t"]:
            for encoding in ["utf-8", "latin-1", "cp1252"]:
                try:
                    df = pl.read_csv(
                        file_path,
                        separator=separator,
                        encoding=encoding,
                        infer_schema_length=1000,
                        ignore_errors=True,
                    )
                    if len(df.columns) >= 4:
                        return self._normalize_columns(df, trade_date)
                except Exception:
                    continue

        raise ValueError(f"Could not parse CSV file: {file_path}")

    def _normalize_columns(
        self, df: pl.DataFrame, trade_date: date | None = None
    ) -> pl.DataFrame:
        """Normalize column names from Portuguese B3 headers to English."""
        rename_map = {}
        for col in df.columns:
            col_stripped = col.strip()
            if col_stripped in POSITIONS_COLUMN_MAP:
                rename_map[col] = POSITIONS_COLUMN_MAP[col_stripped]

        if rename_map:
            df = df.rename(rename_map)

        # Ensure trade_date column exists
        if "trade_date" not in df.columns and trade_date is not None:
            df = df.with_columns(pl.lit(trade_date).alias("trade_date"))
        elif "trade_date" in df.columns:
            # Try to parse date column if it's a string
            if df["trade_date"].dtype == pl.Utf8:
                df = df.with_columns(
                    pl.col("trade_date").str.to_date(format="%Y-%m-%d", strict=False)
                    .fill_null(
                        pl.col("trade_date").str.to_date(format="%d/%m/%Y", strict=False)
                    )
                )

        # Clean ticker column
        if "ticker" in df.columns:
            df = df.with_columns(pl.col("ticker").str.strip_chars())
            # Filter out empty or null tickers
            df = df.filter(pl.col("ticker").is_not_null() & (pl.col("ticker") != ""))

        # Cast numeric columns
        numeric_cols = [
            "num_contracts", "quantity", "financial_volume",
            "avg_rate_lender", "avg_rate_borrower",
        ]
        for col in numeric_cols:
            if col in df.columns and df[col].dtype == pl.Utf8:
                # Handle Brazilian decimal format (comma as decimal separator)
                df = df.with_columns(
                    pl.col(col)
                    .str.replace_all(r"\.", "")  # remove thousands separator
                    .str.replace(",", ".")        # convert decimal separator
                    .cast(pl.Float64, strict=False)
                    .alias(col)
                )

        return df

    def _parse_pdf(self, file_path: Path, trade_date: date | None = None) -> pl.DataFrame:
        """Parse lending data from PDF format using pdfplumber."""
        try:
            import pdfplumber
        except ImportError:
            raise ImportError("pdfplumber is required for PDF parsing: pip install pdfplumber")

        all_rows: list[dict] = []

        with pdfplumber.open(file_path) as pdf:
            for page in pdf.pages:
                tables = page.extract_tables()
                for table in tables:
                    if not table or len(table) < 2:
                        continue

                    # Check if this looks like a lending table
                    header = [str(cell).strip() if cell else "" for cell in table[0]]
                    if not self._is_lending_table(header):
                        continue

                    for row in table[1:]:
                        parsed = self._parse_pdf_row(header, row, trade_date)
                        if parsed:
                            all_rows.append(parsed)

        if not all_rows:
            logger.warning("No lending data found in PDF: %s", file_path)
            return pl.DataFrame(schema={
                "trade_date": pl.Date,
                "ticker": pl.Utf8,
                "num_contracts": pl.Int64,
                "quantity": pl.Int64,
                "financial_volume": pl.Float64,
                "avg_rate_lender": pl.Float64,
                "avg_rate_borrower": pl.Float64,
            })

        return pl.DataFrame(all_rows)

    def _is_lending_table(self, header: list[str]) -> bool:
        """Check if a table header matches lending data patterns."""
        header_text = " ".join(header).lower()
        lending_keywords = ["empréstimo", "emprestimo", "doador", "tomador", "instrumento"]
        return any(kw in header_text for kw in lending_keywords)

    def _parse_pdf_row(
        self, header: list[str], row: list, trade_date: date | None
    ) -> dict | None:
        """Parse a single row from a lending PDF table."""
        if not row or len(row) < 4:
            return None

        cells = [str(cell).strip() if cell else "" for cell in row]
        if not cells[0] or cells[0] == "":
            return None

        result: dict = {}
        for i, h in enumerate(header):
            if i >= len(cells):
                break
            h_stripped = h.strip()
            col_name = POSITIONS_COLUMN_MAP.get(h_stripped)
            if col_name:
                result[col_name] = cells[i]

        if "ticker" not in result:
            return None

        if trade_date and "trade_date" not in result:
            result["trade_date"] = trade_date

        # Convert numeric strings
        for key in ["num_contracts", "quantity", "financial_volume", "avg_rate_lender", "avg_rate_borrower"]:
            if key in result and isinstance(result[key], str):
                try:
                    val = result[key].replace(".", "").replace(",", ".")
                    result[key] = float(val)
                except ValueError:
                    result[key] = None

        return result
