"""
Asset Upload & Thumbnail Library (`brainstorm/assets.py`) for Flow Studio Kit.

Stores uploaded `.mp4`, `.jpg`, `.png`, `.webp` visual elements inside
`data_dir / "assets"` with automatic `.jpg` thumbnails and portable metadata.
"""

from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from .viral_library import resolve_data_dir

_VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".avi"}
_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


class AssetItem(BaseModel):
    asset_id: str
    filename: str
    kind: Literal["video", "image"]
    file_path: str
    thumb_path: str = ""
    file_url: str
    thumb_url: str = ""
    size_bytes: int = 0
    duration_s: float = 0.0
    width: int = 0
    height: int = 0
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class AssetLibrary:
    """Manages local uploaded clips and images in `data_dir / assets/`."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = resolve_data_dir(data_dir)
        self.assets_dir = self.data_dir / "assets"
        self.thumbs_dir = self.assets_dir / "thumbs"
        self.index_path = self.assets_dir / "assets_index.json"

    def _load_index(self) -> list[AssetItem]:
        if not self.index_path.exists():
            return []
        try:
            raw = json.loads(self.index_path.read_text(encoding="utf-8"))
            rows = raw.get("items") if isinstance(raw, dict) else raw
            if not isinstance(rows, list):
                return []
            return [AssetItem.model_validate(r) for r in rows if isinstance(r, dict)]
        except Exception:
            return []

    def _save_index(self, items: list[AssetItem]) -> None:
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "count": len(items),
            "items": [it.model_dump() for it in items],
        }
        self.index_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _probe_video(self, path: Path) -> tuple[float, int, int]:
        try:
            out = subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=width,height:format=duration",
                    "-of",
                    "json",
                    str(path),
                ],
                text=True,
                timeout=8,
            )
            data = json.loads(out)
            streams = data.get("streams") or [{}]
            fmt = data.get("format") or {}
            w = int(streams[0].get("width") or 0)
            h = int(streams[0].get("height") or 0)
            dur = round(float(fmt.get("duration") or 0.0), 2)
            return dur, w, h
        except Exception:
            return 0.0, 0, 0

    def _make_thumbnail(self, src: Path, kind: str, thumb_dest: Path, duration_s: float = 0.0) -> bool:
        self.thumbs_dir.mkdir(parents=True, exist_ok=True)
        if kind == "image":
            try:
                from PIL import Image

                with Image.open(src) as im:
                    im = im.convert("RGB")
                    im.thumbnail((320, 480))
                    im.save(str(thumb_dest), format="JPEG", quality=85)
                return thumb_dest.is_file()
            except Exception:
                return False

        ss = min(0.5, max(0.0, duration_s * 0.25)) if duration_s > 0 else 0.2
        try:
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-loglevel",
                    "error",
                    "-ss",
                    f"{ss:.2f}",
                    "-i",
                    str(src),
                    "-frames:v",
                    "1",
                    "-vf",
                    "scale=320:-2",
                    str(thumb_dest),
                ],
                check=True,
                timeout=10,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if thumb_dest.is_file():
                return True
        except Exception:
            pass

        # Fallback placeholder JPEG if ffmpeg unavailable
        try:
            from PIL import Image, ImageDraw

            im = Image.new("RGB", (320, 420), (24, 24, 32))
            draw = ImageDraw.Draw(im)
            draw.rectangle([10, 10, 310, 410], outline=(253, 224, 71), width=2)
            draw.text((24, 190), f"VIDEO CLIP\n{src.name[:24]}", fill=(253, 224, 71))
            im.save(str(thumb_dest), format="JPEG", quality=82)
            return thumb_dest.is_file()
        except Exception:
            return False

    def save_upload(self, filename: str, content: bytes) -> AssetItem:
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        self.thumbs_dir.mkdir(parents=True, exist_ok=True)

        clean_name = re.sub(r"[^a-zA-Z0-9._-]+", "_", Path(filename).name).strip("_") or "asset.bin"
        ext = Path(clean_name).suffix.lower()
        if ext not in _VIDEO_EXTS and ext not in _IMAGE_EXTS:
            raise ValueError(f"Unsupported asset extension '{ext}'. Allowed: mp4, mov, webm, jpg, png, webp.")

        kind: Literal["video", "image"] = "video" if ext in _VIDEO_EXTS else "image"
        asset_id = f"ast_{uuid4().hex[:10]}"
        dest = self.assets_dir / f"{asset_id}_{clean_name}"
        dest.write_bytes(content)

        dur_s, w, h = (0.0, 0, 0)
        if kind == "video":
            dur_s, w, h = self._probe_video(dest)
        else:
            try:
                from PIL import Image

                with Image.open(dest) as im:
                    w, h = im.size
            except Exception:
                pass

        thumb_dest = self.thumbs_dir / f"{asset_id}.jpg"
        has_thumb = self._make_thumbnail(dest, kind, thumb_dest, duration_s=dur_s)

        item = AssetItem(
            asset_id=asset_id,
            filename=clean_name,
            kind=kind,
            file_path=str(dest.resolve()),
            thumb_path=str(thumb_dest.resolve()) if has_thumb else "",
            file_url=f"/api/assets/file/{asset_id}",
            thumb_url=f"/api/assets/thumb/{asset_id}" if has_thumb else f"/api/assets/file/{asset_id}",
            size_bytes=len(content),
            duration_s=dur_s,
            width=w,
            height=h,
        )

        items = self._load_index()
        items.insert(0, item)
        self._save_index(items)
        return item

    def list_assets(self, kind: str = "") -> list[AssetItem]:
        items = [it for it in self._load_index() if Path(it.file_path).is_file()]
        if kind.strip().lower() in ("video", "image"):
            k = kind.strip().lower()
            items = [it for it in items if it.kind == k]
        return items

    def get_asset(self, asset_id: str) -> AssetItem | None:
        target = asset_id.strip()
        for it in self._load_index():
            if it.asset_id == target:
                return it
        return None

    def resolve_media_path(self, asset_id_or_path: str) -> str:
        val = (asset_id_or_path or "").strip()
        if not val:
            return ""
        found = self.get_asset(val)
        if found and Path(found.file_path).is_file():
            return found.file_path
        return val
