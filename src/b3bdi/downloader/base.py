"""Base types for downloaders."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal, Protocol


@dataclass
class DownloadResult:
    path: Path
    format: Literal["csv", "pdf", "zip"]
    chapter: str
    date: date
    size_bytes: int


class Downloader(Protocol):
    """Protocol that all downloaders must implement."""

    async def download(
        self, target_date: date, chapter: str
    ) -> DownloadResult | None:
        """Download BDI data for a given date and chapter.

        Returns None if the data is not available.
        """
        ...
