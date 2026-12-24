"""
Optional Plugin Adapters for Flow Studio Kit (`adapters/`).

All adapters are optional, non-blocking, and fault-isolated via bounded retries,
timeouts, and circuit breakers so an offline Hub, webhook, or cloud remote
NEVER stalls video generation.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from flow_engine.config import FlowStudioConfig

logger = logging.getLogger("flow_studio.adapters")


class BaseAdapter(ABC):
    name: str = "base"

    @abstractmethod
    def is_enabled(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def on_event(self, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError


class AdapterRegistry:
    """
    Non-blocking event dispatcher for optional storage/webhook/legacy-bridge plugins.
    Uses a background worker thread + bounded queue + simple circuit breaker.
    """

    def __init__(self, adapters: list[BaseAdapter] | None = None, max_queue: int = 256) -> None:
        self._adapters: list[BaseAdapter] = [a for a in (adapters or []) if a.is_enabled()]
        self._queue: queue.Queue[tuple[str, dict[str, Any]] | None] = queue.Queue(maxsize=max_queue)
        self._consecutive_failures: dict[str, int] = {}
        self._open_until: dict[str, float] = {}
        self._stop_event = threading.Event()
        self._worker: threading.Thread | None = None
        if self._adapters:
            self._worker = threading.Thread(target=self._run_loop, name="flow-adapter-dispatch", daemon=True)
            self._worker.start()

    @classmethod
    def from_config(cls, config: "FlowStudioConfig") -> "AdapterRegistry":
        from adapters.drive_rclone import RcloneOffloadAdapter
        from adapters.hub_001 import Hub001Adapter
        from adapters.webhook import HttpWebhookAdapter
        from adapters.zerum_queue import ZerumQueueAdapter

        candidates: list[BaseAdapter] = [
            HttpWebhookAdapter(
                url=config.webhook_url,
                token=config.webhook_token,
                timeout_s=config.webhook_timeout_s,
            ),
            RcloneOffloadAdapter(remote_base=config.rclone_remote),
            Hub001Adapter(hub_url=config.hub_url, enabled=config.hub_enabled),
            ZerumQueueAdapter(staging_dir=config.zerum_staging_dir),
        ]
        return cls(adapters=candidates)

    @property
    def active_adapters(self) -> list[str]:
        return [a.name for a in self._adapters]

    def emit(self, event_type: str, payload: dict[str, Any]) -> bool:
        """Queue an event without blocking the caller. Returns False if queue is full or no adapters enabled."""
        if not self._adapters:
            return False
        try:
            self._queue.put_nowait((event_type, dict(payload)))
            return True
        except queue.Full:
            logger.warning("Adapter queue full; dropping event %s", event_type)
            return False

    def emit_sync(self, event_type: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
        """Dispatch synchronously (intended for tests or explicit CLI triggers)."""
        results: list[dict[str, Any]] = []
        now = time.monotonic()
        for adapter in self._adapters:
            if self._open_until.get(adapter.name, 0.0) > now:
                results.append({"adapter": adapter.name, "ok": False, "skipped": "circuit_open"})
                continue
            try:
                res = adapter.on_event(event_type, payload)
                ok = bool(res.get("ok", True))
                if ok:
                    self._consecutive_failures[adapter.name] = 0
                else:
                    self._record_failure(adapter.name)
                results.append({"adapter": adapter.name, **res})
            except Exception as exc:
                self._record_failure(adapter.name)
                results.append({"adapter": adapter.name, "ok": False, "error": str(exc)})
        return results

    def _record_failure(self, name: str) -> None:
        count = self._consecutive_failures.get(name, 0) + 1
        self._consecutive_failures[name] = count
        if count >= 3:
            # Open circuit for 60s after 3 consecutive failures
            self._open_until[name] = time.monotonic() + 60.0

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                item = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if item is None:
                self._queue.task_done()
                break
            event_type, payload = item
            try:
                self.emit_sync(event_type, payload)
            except Exception as exc:
                logger.debug("Adapter dispatch error for %s: %s", event_type, exc)
            finally:
                self._queue.task_done()

    def close(self, timeout_s: float = 2.0) -> None:
        self._stop_event.set()
        if self._worker and self._worker.is_alive():
            try:
                self._queue.put_nowait(None)
            except queue.Full:
                pass
            self._worker.join(timeout=timeout_s)
