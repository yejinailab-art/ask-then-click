"""The action log: one JSON object a line, secrets and personal details masked before they are written."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from .mask import hide_for_log


def log_folder() -> Path:
    if sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "ask-then-click" / "logs"
    return Path.home() / ".ask-then-click" / "logs"


class Journal:
    """Collects what happened. `listen` functions get the same masked entries, so the window can't show more than the file."""

    def __init__(self, folder: Path | None = None, listen=()):
        self.entries: list[dict] = []
        self.listen = list(listen)
        self.started = time.time()
        self.path: Path | None = None
        if folder is not None:
            folder.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(self.started))
            self.path = folder / f"{stamp}-{os.getpid()}.jsonl"
            handle = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            os.close(handle)

    def note(self, event: str, **facts) -> dict:
        entry = {"t": round(time.time() - self.started, 2), "event": event, **hide_for_log(facts)}
        self.entries.append(entry)
        if self.path:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        for fn in self.listen:
            fn(entry)
        return entry
