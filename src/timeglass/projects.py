"""Explicit local trust registry. Imported capsules never register executable code."""

import importlib
import json
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
from pydantic import Field

from timeglass.models import Contract
from timeglass.sdk import ASGIApp


class TrustedProject(Contract):
    factory: str = Field(pattern=r"^[A-Za-z_][\w.]*:[A-Za-z_]\w*$")
    source_dir: str
    image: str = Field(default="", max_length=200)
    export_files: list[str] = Field(default_factory=list, max_length=1000)


def registry_path() -> Path:
    return Path(os.environ.get("TIMEGLASS_TRUSTED_PROJECTS", ".timeglass/trusted-projects.json")).resolve()


def registered(fixture: str) -> TrustedProject | None:
    path = registry_path()
    if not path.is_file():
        return None
    with path.open("rb") as stream:
        data = stream.read(65537)
    if len(data) > 65536:
        raise ValueError("trusted project registry exceeds limit")
    records = json.loads(data)
    if fixture not in records:
        return None
    result = TrustedProject.model_validate(records[fixture])
    if not Path(result.source_dir).is_absolute():
        result.source_dir = str((path.parent / result.source_dir).resolve())
    return result


@contextmanager
def application(
    project: TrustedProject, transport: httpx.AsyncBaseTransport, *, fixed: bool, controlled: bool
) -> Iterator[ASGIApp]:
    source = Path(project.source_dir).resolve()
    if not source.is_dir():
        raise ValueError("trusted source directory is unavailable")
    module, name = project.factory.split(":")
    sys.path.insert(0, str(source))
    try:
        factory: Any = getattr(importlib.import_module(module), name)
        # The locally trusted factory owns fixture reset and teardown through this context manager.
        with factory(transport=transport, fixed=fixed, controlled=controlled) as app:
            yield app
    finally:
        sys.path.remove(str(source))
