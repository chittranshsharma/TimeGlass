"""Atomic content-addressed storage with bounded decompression and integrity checks."""

import hashlib
import os
import re
import tempfile
import time
import zlib
from pathlib import Path

from filelock import FileLock

from timeglass.models import Capsule, canonical
from timeglass.sdk import redact, safe_url

MAX_CAPSULE_BYTES = 8 * 1024 * 1024
HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def load_capsule(data: bytes) -> Capsule:
    if len(data) > MAX_CAPSULE_BYTES:
        raise ValueError("capsule exceeds 8 MiB import limit")
    return Capsule.model_validate_json(data)


def sanitize_capsule(capsule: Capsule) -> Capsule:
    sanitized = Capsule.model_validate(redact(capsule.model_dump()))
    for action in sanitized.actions:
        action.request.path = safe_url(action.request.path)
    for dependency in sanitized.dependencies:
        dependency.url = safe_url(dependency.url)
    return sanitized


class ArtifactStore:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.max_bytes = (
            min(4096, max(1, int(os.environ.get("TIMEGLASS_MAX_STORAGE_MB", "256")))) * 1024 * 1024
        )

    def path(self, checksum: str) -> Path:
        if not HASH_PATTERN.fullmatch(checksum):
            raise ValueError("invalid artifact hash")
        target = self.root / f"{checksum}.zlib"
        if target.is_symlink():
            raise ValueError("artifact symlinks are forbidden")
        return target

    def put(self, capsule: Capsule) -> str:
        payload = canonical(sanitize_capsule(capsule).model_dump()).encode()
        return self.put_bytes(payload, limit=MAX_CAPSULE_BYTES)

    def put_bytes(self, payload: bytes, *, limit: int = 32 * 1024 * 1024) -> str:
        if len(payload) > limit:
            raise ValueError("capsule exceeds storage limit")
        checksum = hashlib.sha256(payload).hexdigest()
        target = self.path(checksum)
        compressed = zlib.compress(payload)
        with FileLock(str(self.root / ".write.lock"), timeout=10):
            if (
                self.stats()["bytes"] - (target.stat().st_size if target.exists() else 0) + len(compressed)
                > self.max_bytes
            ):
                raise ValueError("artifact storage quota exceeded")
            self._publish(target, compressed)
        return checksum

    def _publish(self, target: Path, compressed: bytes) -> None:
        fd, temporary = tempfile.mkstemp(dir=self.root, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(compressed)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def stats(self) -> dict[str, int]:
        files = [path for path in self.root.glob("*.zlib") if not path.is_symlink()]
        return {
            "artifacts": len(files),
            "bytes": sum(path.stat().st_size for path in files),
            "quota_bytes": self.max_bytes,
        }

    def collect(self, referenced: set[str], *, dry_run: bool = True) -> dict[str, object]:
        selected = []
        removed_bytes = 0
        with FileLock(str(self.root / ".write.lock"), timeout=10):
            for path in self.root.glob("*.zlib"):
                if (
                    path.is_symlink()
                    or not HASH_PATTERN.fullmatch(path.stem)
                    or path.stem in referenced
                    or time.time() - path.stat().st_mtime < 3600
                ):
                    continue
                selected.append(path.stem)
                removed_bytes += path.stat().st_size
                if not dry_run:
                    path.unlink()
        return {
            "dry_run": dry_run,
            "artifacts": len(selected),
            "bytes": removed_bytes,
            "hashes": selected[:100],
        }

    def get(self, checksum: str) -> Capsule:
        return load_capsule(self.get_bytes(checksum, limit=MAX_CAPSULE_BYTES))

    def get_bytes(self, checksum: str, *, limit: int = 32 * 1024 * 1024) -> bytes:
        with self.path(checksum).open("rb") as stream:
            compressed = stream.read(limit + 65537)
        if len(compressed) > limit + 65536:
            raise ValueError("compressed artifact exceeds limit")
        decompressor = zlib.decompressobj()
        payload = decompressor.decompress(compressed, limit + 1)
        if len(payload) > limit or not decompressor.eof or decompressor.unused_data:
            raise ValueError("invalid or oversized compressed artifact")
        if hashlib.sha256(payload).hexdigest() != checksum:
            raise ValueError("artifact integrity check failed")
        return payload
