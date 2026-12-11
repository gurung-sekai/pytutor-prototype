"""Append-only JSON Lines log of learner interactions.

One line per event, so logs can be streamed, grepped or loaded straight into
pandas (``pd.read_json(path, lines=True)``). Hidden labels are recorded here;
this file is the research record and is never served to the browser.

``record`` raises on failure on purpose: the engine must not reveal the
explanation unless the diagnosis was actually saved.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from pytutor.attempts import utc_now


class InteractionLogger:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def record(self, event: str, **fields: Any) -> None:
        entry = {"timestamp": utc_now(), "event": event, **fields}
        line = json.dumps(entry, ensure_ascii=False, default=str)
        with self._lock, self.path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    def read_all(self) -> list[dict[str, Any]]:
        """Convenience for tests and quick analysis."""
        if not self.path.exists():
            return []
        with self.path.open(encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]
