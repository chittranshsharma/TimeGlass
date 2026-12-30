"""Local settings and data locations, shared by every command."""

import os
from pathlib import Path

from dotenv import load_dotenv


def home_dir() -> Path:
    return Path(os.environ.get("TIMEGLASS_HOME") or Path.home() / ".timeglass").resolve()


def env_files() -> list[Path]:
    """Settings files, the winning one first."""
    if configured := os.environ.get("TIMEGLASS_ENV_FILE"):
        return [Path(configured).resolve()]
    return [Path(".env").resolve(), home_dir() / ".env"]


def load_local_env() -> None:
    """Load credentials without logging them. The current folder wins over the home folder."""
    for path in env_files():
        load_dotenv(path, override=False)


def database_url() -> str:
    return os.environ.get("TIMEGLASS_DATABASE_URL") or f"sqlite:///{(home_dir() / 'timeglass.db').as_posix()}"


def data_dir() -> Path:
    return Path(os.environ.get("TIMEGLASS_DATA_DIR") or home_dir() / "artifacts")
