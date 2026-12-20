"""
Optional Hub Bridge adapter (completely decoupled from core; enabled only if FLOW_HUB_ENABLED=1 and FLOW_HUB_URL is set).
"""

from __future__ import annotations

import json
import urllib.request
from typing import Any

from adapters.base import BaseAdapter


class Hub001Adapter(BaseAdapter):
    name = "hub_bridge"

    def __init__(self, hub_url: str = "", enabled: bool = False, timeout_s: float = 4.0) -> None:
        self.hub_url = hub_url.strip().rstrip("/")
        self.enabled = bool(enabled and self.hub_url)
        self.timeout_s = max(0.5, float(timeout_s))

    def is_enabled(self) -> bool:
        return self.enabled

    def on_event(self, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.is_enabled():
            return {"ok": False, "skipped": "disabled"}
        if event_type not in ("job_completed", "pilot_completed"):
            return {"ok": True, "skipped": f"ignored_{event_type}"}

        endpoint = f"{self.hub_url}/api/2fa-cockpit/jit-delivered"
        body = json.dumps({"event": event_type, **payload}, ensure_ascii=False).encode("utf-8")
        try:
            req = urllib.request.Request(
                endpoint,
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                return {"ok": 200 <= resp.status < 300, "status": resp.status}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
