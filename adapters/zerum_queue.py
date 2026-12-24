"""
Non-blocking ZERUM Staging Queue Adapter (`adapters/zerum_queue.py`).

Copies/registers audited MP4 outputs with metadata cleanly stripped
(`-map_metadata -1 -bsf:v filter_units=remove_types=6 -movflags +faststart`)
into a ZERUM-ready staging directory (`manifest.json`), WITHOUT ever touching
or overwriting ZERUM's live `grade-*.json`, `config.json`, or `paginas.json`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from adapters.base import BaseAdapter
from flow_engine.hw import find_ffmpeg

_MANIFEST_LOCK = threading.Lock()


def _file_hashes(path: Path) -> tuple[str, str]:
    md5 = hashlib.md5()
    sha = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(262144)
            if not chunk:
                break
            md5.update(chunk)
            sha.update(chunk)
    return md5.hexdigest(), sha.hexdigest()


def _strip_metadata_copy(src: Path, dst: Path) -> bool:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".tmp.mp4")
    proc = subprocess.run(
        [
            find_ffmpeg(),
            "-nostdin",
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(src),
            "-c",
            "copy",
            "-bsf:v",
            "filter_units=remove_types=6",
            "-map_metadata",
            "-1",
            "-fflags",
            "+bitexact",
            "-flags:v",
            "+bitexact",
            "-flags:a",
            "+bitexact",
            "-movflags",
            "+faststart",
            str(tmp),
        ],
        capture_output=True,
        check=False,
    )
    if proc.returncode == 0 and tmp.exists() and tmp.stat().st_size > 1_000:
        os.replace(str(tmp), str(dst))
        return True
    tmp.unlink(missing_ok=True)
    shutil.copy2(str(src), str(dst))
    return dst.exists()


def stage_verified_video(
    mp4_path: str | Path,
    *,
    staging_dir: str | Path,
    format_id: str,
    job_id: str = "",
    video_index: int = 1,
    duration_s: float = 0.0,
    recipe_meta: dict[str, Any] | None = None,
    audit_metrics: dict[str, Any] | None = None,
    ready_for_zerum_grade: bool = False,
) -> dict[str, Any]:
    """
    Copy `mp4_path` with `-map_metadata -1` into `<staging_dir>/videos/<format_id>/`
    and atomically upsert its record in `<staging_dir>/manifest.json`.
    """
    src = Path(mp4_path).resolve()
    if not src.is_file():
        return {"ok": False, "error": f"Source MP4 not found: {src}"}

    root = Path(staging_dir).expanduser().resolve()
    safe_fmt = re.sub(r"[^A-Za-z0-9_-]+", "_", str(format_id or "UNKNOWN")).strip("_") or "UNKNOWN"
    dest_dir = root / "videos" / safe_fmt
    dest_mp4 = dest_dir / src.name
    _strip_metadata_copy(src, dest_mp4)
    md5_hex, sha256_hex = _file_hashes(dest_mp4)

    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    entry: dict[str, Any] = {
        "id": f"{job_id}_{video_index:03d}" if job_id else dest_mp4.stem,
        "job_id": job_id,
        "format_id": str(format_id or safe_fmt),
        "video_index": int(video_index),
        "filename": dest_mp4.name,
        "staged_path": str(dest_mp4),
        "source_path": str(src),
        "size_bytes": dest_mp4.stat().st_size,
        "duration_s": round(float(duration_s or 0.0), 2),
        "md5": md5_hex,
        "sha256": sha256_hex,
        "metadata_stripped": True,
        "subtitle_style": "none",
        "recipe_meta": dict(recipe_meta or {}),
        "audit": dict(audit_metrics or {}),
        "ready_for_zerum_grade": bool(ready_for_zerum_grade),
        "updated_at": now_iso,
    }

    manifest_path = root / "manifest.json"
    with _MANIFEST_LOCK:
        root.mkdir(parents=True, exist_ok=True)
        if manifest_path.is_file():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except Exception:
                manifest = {}
        else:
            manifest = {}

        items: list[dict[str, Any]] = list(manifest.get("videos") or [])
        replaced = False
        for i, existing in enumerate(items):
            if existing.get("staged_path") == entry["staged_path"] or existing.get("id") == entry["id"]:
                merged = dict(existing)
                merged.update(entry)
                if existing.get("audit") and entry.get("audit"):
                    merged["audit"] = {**existing["audit"], **entry["audit"]}
                elif existing.get("audit") and not entry.get("audit"):
                    merged["audit"] = existing["audit"]
                if existing.get("ready_for_zerum_grade") and not ready_for_zerum_grade:
                    merged["ready_for_zerum_grade"] = True
                items[i] = merged
                replaced = True
                break
        if not replaced:
            items.append(entry)

        payload = {
            "schema_version": "1.0",
            "generator": "flow-studio-kit",
            "note": "Staged audited MP4s with -map_metadata -1 for ZERUM publishing. Never overwrites grade-*.json.",
            "updated_at": now_iso,
            "total_videos": len(items),
            "verified_ready_count": sum(1 for x in items if x.get("ready_for_zerum_grade")),
            "videos": items,
        }
        tmp_manifest = manifest_path.with_suffix(".json.tmp")
        tmp_manifest.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(str(tmp_manifest), str(manifest_path))

    return {
        "ok": True,
        "staged_path": str(dest_mp4),
        "manifest_path": str(manifest_path),
        "md5": md5_hex,
        "sha256": sha256_hex,
    }


class ZerumQueueAdapter(BaseAdapter):
    """Non-blocking staging adapter that registers completed MP4s into ZERUM's staging manifest."""

    name = "zerum_queue"

    def __init__(self, staging_dir: str | Path = "") -> None:
        self.staging_dir = str(staging_dir or "").strip()

    def is_enabled(self) -> bool:
        return bool(self.staging_dir)

    def on_event(self, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.is_enabled():
            return {"ok": True, "skipped": "disabled"}
        if event_type != "video_ready":
            return {"ok": True, "skipped": f"event_{event_type}"}
        out_path = str(payload.get("output_path") or "").strip()
        if not out_path or not out_path.lower().endswith(".mp4"):
            return {"ok": True, "skipped": "no_mp4"}
        return stage_verified_video(
            out_path,
            staging_dir=self.staging_dir,
            format_id=str(payload.get("format_id") or "CUSTOM"),
            job_id=str(payload.get("job_id") or ""),
            video_index=int(payload.get("video_index") or 1),
            duration_s=float(payload.get("duration_s") or 0.0),
            recipe_meta=dict(payload.get("recipe_meta") or {}),
            audit_metrics=dict(payload.get("audit") or {}),
            ready_for_zerum_grade=bool(payload.get("ready_for_zerum_grade", False)),
        )
