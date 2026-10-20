"""Load local environment settings without logging credentials."""

import os
from pathlib import Path

from dotenv import load_dotenv


def load_local_env() -> None:
    path = Path(os.environ.get("TIMEGLASS_ENV_FILE", ".env"))
    load_dotenv(path, override=False)
