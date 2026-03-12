"""Direct HTTP downloader for B3 BDI data."""

import asyncio
import logging
from datetime import date
from pathlib import Path

import httpx

from b3bdi.config import settings
from b3bdi.downloader.base import DownloadResult

logger = logging.getLogger(__name__)

# Known BDI chapter mappings
BDI_CHAPTERS = {
    "clearing": "05",       # Clearing (includes securities lending)
    "renda_variavel": "03", # Equities
    "renda_fixa": "02",     # Fixed income
    "derivativos": "04",    # Derivatives
    "resumo": "01",         # Summary
}


class DirectDownloader:
    """Downloads BDI files via direct HTTP requests to known URL patterns."""

    def __init__(self) -> None:
        self.headers = {
            "User-Agent": settings.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
            "Referer": "https://arquivos.b3.com.br/bdi/tabelas",
        }

    def _build_url(self, target_date: date, chapter: str, fmt: str = "csv") -> str:
        """Build the download URL for a BDI chapter.

        Known patterns:
        - PDF: {base}/download/bdi/{YYYY-MM-DD}/BDI_{chapter}_{YYYYMMDD}.pdf
        - CSV: Similar pattern with .csv extension
        """
        date_path = target_date.strftime("%Y-%m-%d")
        date_file = target_date.strftime("%Y%m%d")
        ch_num = BDI_CHAPTERS.get(chapter, chapter)
        return f"{settings.b3_bdi_base}/download/bdi/{date_path}/BDI_{ch_num}_{date_file}.{fmt}"

    def _tick_data_url(self, target_date: date) -> str:
        """Build tick data download URL."""
        date_str = target_date.strftime("%Y-%m-%d")
        return f"{settings.b3_api_base}/tickercsv/{date_str}"

    def _output_path(self, target_date: date, chapter: str, fmt: str) -> Path:
        """Build the local output file path."""
        date_dir = settings.raw_dir / target_date.strftime("%Y-%m-%d")
        date_dir.mkdir(parents=True, exist_ok=True)
        date_file = target_date.strftime("%Y%m%d")
        ch_num = BDI_CHAPTERS.get(chapter, chapter)
        return date_dir / f"BDI_{ch_num}_{date_file}.{fmt}"

    async def download(
        self, target_date: date, chapter: str, formats: list[str] | None = None
    ) -> DownloadResult | None:
        """Download a BDI chapter, trying CSV first then PDF.

        Args:
            target_date: The trading date to download.
            chapter: Chapter key (e.g., 'clearing', 'renda_variavel') or number.
            formats: List of formats to try, in order. Defaults to ['csv', 'pdf'].

        Returns:
            DownloadResult on success, None if all formats fail.
        """
        if formats is None:
            formats = ["csv", "pdf"]

        for fmt in formats:
            result = await self._try_download(target_date, chapter, fmt)
            if result is not None:
                return result

        logger.warning(
            "All format attempts failed for chapter=%s date=%s", chapter, target_date
        )
        return None

    async def _try_download(
        self, target_date: date, chapter: str, fmt: str
    ) -> DownloadResult | None:
        """Attempt to download a single format with retries."""
        url = self._build_url(target_date, chapter, fmt)
        output_path = self._output_path(target_date, chapter, fmt)

        for attempt in range(1, settings.download_retries + 1):
            try:
                async with httpx.AsyncClient(
                    timeout=settings.download_timeout, follow_redirects=True
                ) as client:
                    logger.info(
                        "Downloading %s (attempt %d/%d)",
                        url, attempt, settings.download_retries,
                    )
                    response = await client.get(url, headers=self.headers)

                    if response.status_code == 200:
                        content = response.content
                        if len(content) < 100:
                            logger.warning("Response too small (%d bytes), skipping", len(content))
                            return None

                        output_path.write_bytes(content)
                        logger.info(
                            "Downloaded %s (%d bytes) -> %s",
                            url, len(content), output_path,
                        )
                        return DownloadResult(
                            path=output_path,
                            format=fmt,  # type: ignore[arg-type]
                            chapter=chapter,
                            date=target_date,
                            size_bytes=len(content),
                        )

                    if response.status_code == 404:
                        logger.info("Not found: %s", url)
                        return None

                    if response.status_code == 403:
                        logger.warning(
                            "Access denied (403) for %s — may need browser fallback", url
                        )
                        return None

                    logger.warning(
                        "HTTP %d for %s (attempt %d)",
                        response.status_code, url, attempt,
                    )

            except httpx.HTTPError as exc:
                logger.warning("HTTP error downloading %s: %s (attempt %d)", url, exc, attempt)

            if attempt < settings.download_retries:
                delay = 2 ** attempt
                logger.info("Retrying in %ds...", delay)
                await asyncio.sleep(delay)

        return None

    async def download_tick_data(self, target_date: date) -> DownloadResult | None:
        """Download intraday tick data (ZIP of CSVs)."""
        url = self._tick_data_url(target_date)
        date_dir = settings.raw_dir / target_date.strftime("%Y-%m-%d")
        date_dir.mkdir(parents=True, exist_ok=True)
        output_path = date_dir / f"ticks_{target_date.strftime('%Y%m%d')}.zip"

        for attempt in range(1, settings.download_retries + 1):
            try:
                async with httpx.AsyncClient(
                    timeout=settings.download_timeout, follow_redirects=True
                ) as client:
                    response = await client.get(url, headers=self.headers)
                    if response.status_code == 200 and len(response.content) > 100:
                        output_path.write_bytes(response.content)
                        return DownloadResult(
                            path=output_path,
                            format="zip",
                            chapter="tick_data",
                            date=target_date,
                            size_bytes=len(response.content),
                        )
                    if response.status_code in (403, 404):
                        return None
            except httpx.HTTPError as exc:
                logger.warning("Tick data download error: %s (attempt %d)", exc, attempt)

            if attempt < settings.download_retries:
                await asyncio.sleep(2 ** attempt)

        return None
