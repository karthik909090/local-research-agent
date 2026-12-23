"""A small on-disk cache, so the same page is not downloaded twice in a day."""

import hashlib
import json
import time
from pathlib import Path

from . import config


class Cache:
    def __init__(self, folder: Path | None):
        self.folder = folder  # None switches the cache off

    def _path(self, kind: str, key: str) -> Path:
        name = hashlib.sha256(f"{kind}\n{key}".encode()).hexdigest()[:32]
        return self.folder / f"{name}.json"

    def get(self, kind: str, key: str):
        """Return the saved value, or None if it is missing, old or damaged."""
        if self.folder is None:
            return None
        try:
            saved = json.loads(self._path(kind, key).read_text(encoding="utf-8"))
            fresh = time.time() - saved["time"] < config.CACHE_HOURS * 3600
            return saved["value"] if fresh else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def put(self, kind: str, key: str, value) -> None:
        if self.folder is None:
            return
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            text = json.dumps({"time": time.time(), "value": value}, ensure_ascii=False)
            self._path(kind, key).write_text(text, encoding="utf-8")
            files = sorted(self.folder.glob("*.json"), key=lambda f: f.stat().st_mtime)
            for old in files[: -config.CACHE_FILES]:
                old.unlink()
        except OSError:
            pass  # a cache that cannot be written must never stop a run
