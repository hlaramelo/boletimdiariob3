"""CLI entry point for the B3 BDI data pipeline."""

import asyncio
import logging
from datetime import date, timedelta

import typer
from rich.console import Console
from rich.table import Table

from b3bdi.config import settings

app = typer.Typer(name="b3bdi", help="B3 Boletim Diário data pipeline")
console = Console()


def setup_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


@app.command()
def run(
    date_str: str = typer.Option(None, "--date", "-d", help="Target date (YYYY-MM-DD). Defaults to today."),
    verbose: bool = typer.Option(False, "--verbose", "-v"),
) -> None:
    """Run the daily pipeline for a specific date."""
    setup_logging(verbose)
    from b3bdi.pipeline.orchestrator import PipelineOrchestrator

    target = date.fromisoformat(date_str) if date_str else date.today()
    orchestrator = PipelineOrchestrator()
    summary = asyncio.run(orchestrator.run(target))

    if summary["status"] == "success":
        console.print(f"[green]Pipeline completed successfully for {target}[/green]")
    elif summary["status"] == "partial":
        console.print(f"[yellow]Pipeline partially completed for {target}[/yellow]")
    else:
        console.print(f"[red]Pipeline failed for {target}[/red]")

    console.print(f"  Lending rows: {summary['lending_rows']}")
    console.print(f"  Equities rows: {summary['equities_rows']}")
    if summary["errors"]:
        console.print(f"  Errors: {', '.join(summary['errors'])}")


@app.command()
def backfill(
    start: str = typer.Argument(..., help="Start date (YYYY-MM-DD)"),
    end: str = typer.Argument(None, help="End date (YYYY-MM-DD). Defaults to today."),
    verbose: bool = typer.Option(False, "--verbose", "-v"),
) -> None:
    """Backfill historical data for a date range."""
    setup_logging(verbose)
    from b3bdi.pipeline.orchestrator import PipelineOrchestrator

    start_date = date.fromisoformat(start)
    end_date = date.fromisoformat(end) if end else date.today()

    orchestrator = PipelineOrchestrator()
    results = asyncio.run(orchestrator.backfill(start_date, end_date))

    ok = sum(1 for r in results if r["status"] == "success")
    partial = sum(1 for r in results if r["status"] == "partial")
    failed = sum(1 for r in results if r["status"] == "failed")
    console.print(f"Backfill complete: {ok} ok, {partial} partial, {failed} failed out of {len(results)} days")


@app.command()
def query(
    sql: str = typer.Argument(..., help="SQL query to execute against the DuckDB database"),
    verbose: bool = typer.Option(False, "--verbose", "-v"),
) -> None:
    """Execute a SQL query against the BDI database."""
    setup_logging(verbose)
    from b3bdi.storage.database import Database
    from b3bdi.storage.repository import Repository

    db = Database()
    repo = Repository(db)

    try:
        df = repo.query_sql(sql)
        console.print(str(df))
    except Exception as exc:
        console.print(f"[red]Query error: {exc}[/red]")
        raise typer.Exit(1)


@app.command()
def top_shorted(
    n: int = typer.Option(20, "--top", "-n", help="Number of stocks to show"),
    verbose: bool = typer.Option(False, "--verbose", "-v"),
) -> None:
    """Show the top N most shorted stocks on the latest date."""
    setup_logging(verbose)
    from b3bdi.analytics.lending_signals import LendingSignals

    signals = LendingSignals()
    df = signals.top_shorted(n)

    if df.is_empty():
        console.print("[yellow]No lending data available yet. Run the pipeline first.[/yellow]")
        return

    table = Table(title=f"Top {n} Most Shorted Stocks")
    table.add_column("Ticker", style="cyan")
    table.add_column("Date")
    table.add_column("Quantity", justify="right")
    table.add_column("Volume", justify="right")
    table.add_column("Lender Rate", justify="right")
    table.add_column("Borrower Rate", justify="right")

    for row in df.iter_rows(named=True):
        table.add_row(
            row.get("ticker", ""),
            str(row.get("trade_date", "")),
            f"{row.get('quantity', 0):,}" if row.get("quantity") else "-",
            f"{row.get('financial_volume', 0):,.2f}" if row.get("financial_volume") else "-",
            f"{row.get('avg_rate_lender', 0):.2f}%" if row.get("avg_rate_lender") else "-",
            f"{row.get('avg_rate_borrower', 0):.2f}%" if row.get("avg_rate_borrower") else "-",
        )

    console.print(table)


@app.command()
def changes(
    days: int = typer.Option(5, "--days", "-d", help="Lookback period in trading days"),
    verbose: bool = typer.Option(False, "--verbose", "-v"),
) -> None:
    """Show day-over-day changes in lending positions."""
    setup_logging(verbose)
    from b3bdi.analytics.lending_signals import LendingSignals

    signals = LendingSignals()
    df = signals.daily_changes(lookback_days=days)

    if df.is_empty():
        console.print("[yellow]Not enough data for change analysis. Need at least 2 days.[/yellow]")
        return

    table = Table(title="Lending Position Changes (Top Movers)")
    table.add_column("Ticker", style="cyan")
    table.add_column("Date")
    table.add_column("Quantity", justify="right")
    table.add_column("Change", justify="right")
    table.add_column("Change %", justify="right")
    table.add_column("Rate Chg", justify="right")

    for row in df.head(30).iter_rows(named=True):
        delta = row.get("delta_quantity", 0) or 0
        delta_pct = row.get("delta_pct", 0) or 0
        style = "red" if delta > 0 else "green" if delta < 0 else ""
        table.add_row(
            row.get("ticker", ""),
            str(row.get("trade_date", "")),
            f"{row.get('quantity', 0):,}" if row.get("quantity") else "-",
            f"[{style}]{delta:+,}[/{style}]",
            f"[{style}]{delta_pct:+.1f}%[/{style}]",
            f"{row.get('rate_change', 0):+.2f}" if row.get("rate_change") else "-",
        )

    console.print(table)


@app.command()
def init_db(verbose: bool = typer.Option(False, "--verbose", "-v")) -> None:
    """Initialize the database schema."""
    setup_logging(verbose)
    from b3bdi.storage.database import Database

    settings.ensure_dirs()
    db = Database()
    db.initialize()
    console.print(f"[green]Database initialized at {settings.db_path}[/green]")


if __name__ == "__main__":
    app()
