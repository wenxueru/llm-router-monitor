"""Read a batch of Prometheus worker metrics from a shared gzip JSON file."""

import gzip
import json
import logging
import time
import zlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WorkerSnapshot:
    """A passive source for workers identified by base URL and expected model."""

    path: Path
    session_id: str
    models: Mapping[str, str]
    stop: Event = field(default_factory=Event)
    max_age: float = 24

    def read(self, worker_urls: Iterable[str]) -> dict[str, str]:
        """Return fresh Prometheus text for the requested workers, omitting missing observations."""
        # Keep the expected model for this poll even if discovery updates the mapping during a retry.
        targets = {url: model for url in worker_urls if (model := self.models.get(url)) is not None}
        if not targets:
            return {}

        # A shared filesystem may briefly hide a file during atomic replacement.
        # Reopen the path on each attempt and let shutdown interrupt the backoff.
        for attempt, delay in enumerate((0, 0.10, 0.25, 0.50, 0.50)):
            if self.stop.is_set() or (delay and self.stop.wait(delay)):
                return {}
            try:
                snapshot = json.loads(gzip.decompress(self.path.read_bytes()))
                now = time.time()
                if snapshot["sid"] != self.session_id or not now - self.max_age < snapshot["at"] < now + 5:
                    return {}
                models, metrics = snapshot["models"], snapshot["metrics"]
                if not isinstance(models, dict) or not isinstance(metrics, dict):
                    raise ValueError("Expected worker maps")
            except (OSError, EOFError, zlib.error, ValueError, KeyError, TypeError, RecursionError) as exc:
                reason = type(exc).__name__
                continue

            result = {}
            for url, expected in targets.items():
                text = metrics.get(url)
                if models.get(url) == expected and isinstance(text, str) and text and not text.isspace():
                    result[url] = text
            if attempt:
                logger.info("Read %s after %d retries (%d/%d workers)", self.path.name, attempt, len(result), len(targets))
            return result

        logger.warning("Worker snapshot %s unavailable after retries (%s)", self.path.name, reason)
        return {}
