from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field, SecretStr


class Secrets(BaseModel):
    mt5_broker: str = "exness_demo"
    mt5_login: int
    mt5_password: SecretStr
    mt5_server: str
    mt5_path: str

    telegram_bot_token: SecretStr | None = None
    telegram_channel_id: str | None = None
    telegram_allowed_chat_ids: list[int] = Field(default_factory=list)

    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:14b"

    fred_api_key: SecretStr | None = None

    scalp_env: str = "dev"
    log_level: str = "INFO"


def load_env(env_file: Path | str | None = None) -> None:
    if env_file is None:
        env_file = Path(__file__).resolve().parents[3] / ".env"
    if Path(env_file).exists():
        load_dotenv(env_file, override=False)


def _parse_chat_ids(raw: str | None) -> list[int]:
    if not raw:
        return []
    return [int(s.strip()) for s in raw.split(",") if s.strip()]


def load_secrets(env_file: Path | str | None = None) -> Secrets:
    load_env(env_file)
    required = ["MT5_LOGIN", "MT5_PASSWORD", "MT5_SERVER", "MT5_PATH"]
    missing = [k for k in required if not os.getenv(k)]
    if missing:
        raise ValueError(
            f"Missing required env vars: {', '.join(missing)}. "
            f"Copy .env.example to .env and fill in values."
        )
    return Secrets(
        mt5_broker=os.getenv("MT5_BROKER", "exness_demo"),
        mt5_login=int(os.getenv("MT5_LOGIN", "0")),
        mt5_password=SecretStr(os.getenv("MT5_PASSWORD", "")),
        mt5_server=os.getenv("MT5_SERVER", ""),
        mt5_path=os.getenv("MT5_PATH", ""),
        telegram_bot_token=(
            SecretStr(os.environ["TELEGRAM_BOT_TOKEN"])
            if os.getenv("TELEGRAM_BOT_TOKEN")
            else None
        ),
        telegram_channel_id=os.getenv("TELEGRAM_CHANNEL_ID"),
        telegram_allowed_chat_ids=_parse_chat_ids(os.getenv("TELEGRAM_ALLOWED_CHAT_IDS")),
        ollama_host=os.getenv("OLLAMA_HOST", "http://localhost:11434"),
        ollama_model=os.getenv("OLLAMA_MODEL", "qwen2.5:14b"),
        fred_api_key=(
            SecretStr(os.environ["FRED_API_KEY"]) if os.getenv("FRED_API_KEY") else None
        ),
        scalp_env=os.getenv("SCALP_ENV", "dev"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
    )
