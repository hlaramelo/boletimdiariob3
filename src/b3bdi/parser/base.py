"""Base types for parsers."""

from pathlib import Path
from typing import Protocol

import polars as pl


class Parser(Protocol):
    """Protocol for BDI data parsers."""

    def parse(self, file_path: Path) -> pl.DataFrame:
        """Parse a BDI file into a Polars DataFrame."""
        ...
