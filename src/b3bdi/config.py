"""Application configuration via environment variables."""

from pathlib import Path

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    model_config = {"env_prefix": "B3BDI_"}

    # Paths
    data_dir: Path = Path("data")
    raw_dir: Path = Path("data/raw")
    parquet_dir: Path = Path("data/parquet")
    db_path: Path = Path("data/b3bdi.duckdb")

    # Download settings
    download_timeout: int = 60
    download_retries: int = 3
    download_delay: float = 5.0  # seconds between requests to B3
    user_agent: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )

    # B3 base URLs
    b3_bdi_base: str = "https://arquivos.b3.com.br/bdi"
    b3_api_base: str = "https://arquivos.b3.com.br/apinegocios"
    b3_tabelas_base: str = "https://arquivos.b3.com.br/tabelas"

    # Alerts (optional)
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None
    slack_webhook_url: str | None = None

    @property
    def raw_path(self) -> Path:
        return self.raw_dir

    @property
    def parquet_path(self) -> Path:
        return self.parquet_dir

    def ensure_dirs(self) -> None:
        """Create data directories if they don't exist."""
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self.parquet_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
