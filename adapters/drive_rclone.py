"""
Optional Rclone cloud offload adapter (16-thread transfer, disabled unless FLOW_RCLONE_REMOTE is set).
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

from adapters.base import BaseAdapter


class RcloneOffloadAdapter(BaseAdapter):
    name = "rclone_offload"

    def __init__(self, remote_base: str = "", timeout_s: int = 300) -> None:
        self.remote_base = remote_base.strip().rstrip("/")
        self.timeout_s = max(10, int(timeout_s))

    def is_enabled(self) -> bool:
        return bool(self.remote_base and shutil.which("rclone"))

    def on_event(self, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.is_enabled():
            return {"ok": False, "skipped": "disabled_or_no_rclone"}
        if event_type not in ("job_completed", "video_ready"):
            return {"ok": True, "skipped": f"ignored_{event_type}"}

        src = payload.get("output_path") or payload.get("output_dir")
        if not src or not Path(str(src)).exists():
            return {"ok": False, "error": "missing_source_path"}

        job_id = str(payload.get("job_id") or "default")
        dest = f"{self.remote_base}/{job_id}"
        cmd = [
            "rclone",
            "copy",
            str(src),
            dest,
            "--transfers",
            "8",
            "--checkers",
            "8",
            "--retries",
            "2",
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=self.timeout_s, check=False)
            return {"ok": proc.returncode == 0, "dest": dest, "stderr": (proc.stderr or "")[-200:]}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
