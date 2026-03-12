"""Daily pipeline orchestrator — download, parse, store, analyze."""

import asyncio
import logging
import uuid
from datetime import date, datetime

from b3bdi.config import settings
from b3bdi.downloader.direct import DirectDownloader
from b3bdi.parser.equities import EquitiesParser
from b3bdi.parser.lending import LendingParser
from b3bdi.storage.database import Database
from b3bdi.storage.repository import Repository

logger = logging.getLogger(__name__)


class PipelineOrchestrator:
    """Orchestrates the daily BDI data pipeline."""

    def __init__(self) -> None:
        self.downloader = DirectDownloader()
        self.lending_parser = LendingParser()
        self.equities_parser = EquitiesParser()
        self.db = Database()
        self.repo = Repository(self.db)

    async def run(self, target_date: date | None = None) -> dict:
        """Execute the full pipeline for a given date.

        Args:
            target_date: Date to process. Defaults to yesterday (most recent trading day).

        Returns:
            Summary dict with status, counts, and any errors.
        """
        if target_date is None:
            target_date = date.today()

        run_id = str(uuid.uuid4())[:8]
        started_at = datetime.now().isoformat()
        chapters_ok: list[str] = []
        errors: list[str] = []

        logger.info("Pipeline run %s starting for date %s", run_id, target_date)
        settings.ensure_dirs()
        self.db.initialize()

        # Download and process each chapter
        lending_count = await self._process_lending(target_date, chapters_ok, errors)
        equities_count = await self._process_equities(target_date, chapters_ok, errors)

        completed_at = datetime.now().isoformat()
        status = "success" if not errors else ("partial" if chapters_ok else "failed")

        # Log the run
        self.repo.log_pipeline_run(
            run_id=run_id,
            run_date=target_date,
            started_at=started_at,
            completed_at=completed_at,
            status=status,
            chapters_ok=chapters_ok,
            errors=errors,
        )

        summary = {
            "run_id": run_id,
            "date": str(target_date),
            "status": status,
            "lending_rows": lending_count,
            "equities_rows": equities_count,
            "chapters_ok": chapters_ok,
            "errors": errors,
        }
        logger.info("Pipeline run %s completed: %s", run_id, summary)
        return summary

    async def _process_lending(
        self, target_date: date, chapters_ok: list[str], errors: list[str]
    ) -> int:
        """Download and process securities lending data."""
        try:
            result = await self.downloader.download(target_date, "clearing")
            if result is None:
                errors.append("clearing: download failed (no data available)")
                return 0

            df = self.lending_parser.parse(result.path, trade_date=target_date)
            count = self.repo.upsert_lending_positions(df)
            chapters_ok.append("clearing")
            logger.info("Processed %d lending positions for %s", count, target_date)
            return count

        except Exception as exc:
            msg = f"clearing: {exc}"
            logger.error("Error processing lending: %s", msg)
            errors.append(msg)
            return 0

    async def _process_equities(
        self, target_date: date, chapters_ok: list[str], errors: list[str]
    ) -> int:
        """Download and process equity market data."""
        try:
            result = await self.downloader.download(target_date, "renda_variavel")
            if result is None:
                errors.append("renda_variavel: download failed (no data available)")
                return 0

            df = self.equities_parser.parse(result.path, trade_date=target_date)
            count = self.repo.upsert_equity_quotes(df)
            chapters_ok.append("renda_variavel")
            logger.info("Processed %d equity quotes for %s", count, target_date)
            return count

        except Exception as exc:
            msg = f"renda_variavel: {exc}"
            logger.error("Error processing equities: %s", msg)
            errors.append(msg)
            return 0

    async def backfill(self, start_date: date, end_date: date) -> list[dict]:
        """Run the pipeline for a range of dates.

        Skips weekends automatically.
        """
        results = []
        current = start_date
        while current <= end_date:
            # Skip weekends (Saturday=5, Sunday=6)
            if current.weekday() < 5:
                logger.info("Backfilling %s", current)
                summary = await self.run(current)
                results.append(summary)
                # Respect B3 rate limits
                await asyncio.sleep(settings.download_delay)
            current = current + __import__("datetime").timedelta(days=1)
        return results
