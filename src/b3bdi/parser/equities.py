"""Parser for B3 equity market data (BDI Chapter 03 - Renda Variável)."""

import logging
from datetime import date
from pathlib import Path

import polars as pl

logger = logging.getLogger(__name__)

EQUITIES_COLUMN_MAP = {
    "Codigo": "ticker",
    "CodNeg": "ticker",
    "Cod Neg": "ticker",
    "CodigoNegociacao": "ticker",
    "Empresa": "company",
    "EmpresaAcao": "company",
    "NomRes": "company",
    "Abertura": "open_price",
    "PreAbe": "open_price",
    "Minimo": "low_price",
    "PreMin": "low_price",
    "Maximo": "high_price",
    "PreMax": "high_price",
    "Medio": "avg_price",
    "PreMed": "avg_price",
    "Ultimo": "close_price",
    "PreUlt": "close_price",
    "Variacao": "change_pct",
    "Volume": "volume",
    "VolTot": "volume",
    "Negocios": "num_trades",
    "QtdNeg": "num_trades",
    "Qtd Neg": "num_trades",
}


class EquitiesParser:
    """Parse equity quote data from BDI Chapter 03."""

    def parse(self, file_path: Path, trade_date: date | None = None) -> pl.DataFrame:
        suffix = file_path.suffix.lower()
        if suffix == ".csv":
            return self._parse_csv(file_path, trade_date)
        raise ValueError(f"Unsupported format for equities: {suffix}")

    def _parse_csv(self, file_path: Path, trade_date: date | None = None) -> pl.DataFrame:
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
                        return self._normalize(df, trade_date)
                except Exception:
                    continue
        raise ValueError(f"Could not parse CSV: {file_path}")

    def _normalize(self, df: pl.DataFrame, trade_date: date | None = None) -> pl.DataFrame:
        rename_map = {}
        for col in df.columns:
            col_stripped = col.strip()
            if col_stripped in EQUITIES_COLUMN_MAP:
                rename_map[col] = EQUITIES_COLUMN_MAP[col_stripped]
        if rename_map:
            df = df.rename(rename_map)

        if "trade_date" not in df.columns and trade_date is not None:
            df = df.with_columns(pl.lit(trade_date).alias("trade_date"))

        if "ticker" in df.columns:
            df = df.with_columns(pl.col("ticker").str.strip_chars())
            df = df.filter(pl.col("ticker").is_not_null() & (pl.col("ticker") != ""))

        price_cols = ["open_price", "low_price", "high_price", "avg_price", "close_price", "change_pct"]
        for col in price_cols:
            if col in df.columns and df[col].dtype == pl.Utf8:
                df = df.with_columns(
                    pl.col(col)
                    .str.replace_all(r"\.", "")
                    .str.replace(",", ".")
                    .cast(pl.Float64, strict=False)
                    .alias(col)
                )

        int_cols = ["volume", "num_trades"]
        for col in int_cols:
            if col in df.columns and df[col].dtype == pl.Utf8:
                df = df.with_columns(
                    pl.col(col)
                    .str.replace_all(r"\.", "")
                    .str.replace(",", ".")
                    .cast(pl.Int64, strict=False)
                    .alias(col)
                )

        return df
