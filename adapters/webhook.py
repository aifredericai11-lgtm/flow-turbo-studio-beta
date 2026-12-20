"""
Generic non-blocking HTTP Webhook adapter with bounded retries & backoff.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any

from adapters.base import BaseAdapter


class HttpWebhookAdapter(BaseAdapter):
    name = "http_webhook"

    def __init__(
        self,
        url: str = "",
        token: str = "",
        timeout_s: float = 5.0,
        max_retries: int = 2,
    ) -> None:
        self.url = url.strip()
        self.token = token.strip()
        self.timeout_s = max(0.5, float(timeout_s))
        self.max_retries = max(0, int(max_retries))

    def is_enabled(self) -> bool:
        return bool(self.url)

    def on_event(self, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.is_enabled():
            return {"ok": False, "skipped": "disabled"}

        body = json.dumps({"event": event_type, "payload": payload}, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json", "User-Agent": "flow-studio-kit/0.5.4"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        last_err = ""
        for attempt in range(self.max_retries + 1):
            try:
                req = urllib.request.Request(self.url, data=body, headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                    return {"ok": 200 <= resp.status < 300, "status": resp.status}
            except Exception as exc:
                last_err = str(exc)
                if attempt < self.max_retries:
                    time.sleep(min(1.5, 0.3 * (2**attempt)))
        return {"ok": False, "error": last_err}
