"""
Cross-platform hardware & Chrome/FFmpeg discovery (Windows NVENC, macOS VideoToolbox, Linux).
Zero hardcoded user or workspace paths.
"""

from __future__ import annotations

import glob
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flow_engine.config import FlowStudioConfig

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"

_ENCODER_CACHE: str | None = None


def _locate_media_binary(name: str) -> str:
    if IS_MAC or not IS_WIN:
        for candidate in (
            f"/opt/homebrew/bin/{name}",
            f"/usr/local/bin/{name}",
            os.path.expanduser(f"~/.local/bin/{name}"),
        ):
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate

    found = shutil.which(name)
    if found:
        return found

    if IS_WIN:
        patterns = [
            os.path.expandvars(rf"%LOCALAPPDATA%\Microsoft\WinGet\Packages\*FFmpeg*\**\bin\{name}.exe"),
            rf"C:\ffmpeg\bin\{name}.exe",
            os.path.expandvars(rf"%USERPROFILE%\scoop\apps\ffmpeg\current\bin\{name}.exe"),
            rf"C:\ProgramData\chocolatey\bin\{name}.exe",
        ]
        for pat in patterns:
            matches = glob.glob(pat, recursive=True)
            if matches:
                return matches[0]
    return name


FFMPEG_BIN: str = _locate_media_binary("ffmpeg")
FFPROBE_BIN: str = _locate_media_binary("ffprobe")


def find_ffmpeg() -> str:
    return FFMPEG_BIN


def find_ffprobe() -> str:
    return FFPROBE_BIN


def _test_ffmpeg_encoder(encoder: str) -> bool:
    try:
        proc = subprocess.run(
            [
                FFMPEG_BIN,
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=black:s=256x256:d=0.1",
                "-frames:v",
                "1",
                "-c:v",
                encoder,
                "-pix_fmt",
                "yuv420p",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            timeout=6,
            check=False,
        )
        return proc.returncode == 0
    except Exception:
        return False


def detect_h264_encoder(force_refresh: bool = False) -> str:
    """Return 'h264_videotoolbox' (macOS), 'h264_nvenc' (NVIDIA), or 'libx264' (CPU fallback)."""
    global _ENCODER_CACHE
    if _ENCODER_CACHE is not None and not force_refresh:
        return _ENCODER_CACHE

    order = ["h264_videotoolbox", "libx264"] if IS_MAC else ["h264_nvenc", "libx264"]
    for enc in order:
        if enc == "libx264" or _test_ffmpeg_encoder(enc):
            _ENCODER_CACHE = enc
            return enc
    _ENCODER_CACHE = "libx264"
    return _ENCODER_CACHE


def ffmpeg_h264_args(
    bitrate: str = "2.4M",
    maxrate: str = "3.4M",
    bufsize: str = "5M",
    cq: int = 23,
    fast: bool = False,
) -> list[str]:
    """Return hardware-accelerated H.264 FFmpeg flags for the local machine."""
    enc = detect_h264_encoder()
    if enc == "h264_videotoolbox":
        return [
            "-c:v",
            "h264_videotoolbox",
            "-b:v",
            bitrate,
            "-maxrate",
            maxrate,
            "-bufsize",
            bufsize,
            "-allow_sw",
            "1",
            "-pix_fmt",
            "yuv420p",
        ]
    if enc == "h264_nvenc":
        return [
            "-c:v",
            "h264_nvenc",
            "-preset",
            "p1" if fast else "p4",
            "-rc",
            "vbr",
            "-cq",
            str(cq),
            "-b:v",
            bitrate,
            "-maxrate",
            maxrate,
            "-bufsize",
            bufsize,
            "-pix_fmt",
            "yuv420p",
        ]
    return [
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast" if fast else "veryfast",
        "-crf",
        str(cq),
        "-pix_fmt",
        "yuv420p",
    ]


def hardware_summary() -> dict[str, object]:
    enc = detect_h264_encoder()
    threads = os.cpu_count() or 4
    arch = platform.machine() or "x64"
    ffmpeg_ok = bool(shutil.which(FFMPEG_BIN) or Path(FFMPEG_BIN).is_file())
    ffprobe_ok = bool(shutil.which(FFPROBE_BIN) or Path(FFPROBE_BIN).is_file())
    return {
        "platform": sys.platform,
        "arch": arch,
        "cpu_threads": threads,
        "video_encoder": enc,
        "nvenc": enc == "h264_nvenc",
        "ffmpeg_bin": FFMPEG_BIN,
        "ffmpeg_available": ffmpeg_ok,
        "ffprobe_available": ffprobe_ok,
    }


def find_chrome_binary() -> str:
    if IS_MAC:
        candidates = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            os.path.expanduser("~/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
        ]
        for c in candidates:
            if os.path.isfile(c):
                return c
    elif IS_WIN:
        candidates = [
            os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        ]
        for c in candidates:
            if os.path.isfile(c):
                return c
    else:
        for b in ("google-chrome", "google-chrome-stable", "chromium-browser", "chromium"):
            p = shutil.which(b)
            if p:
                return p
    raise FileNotFoundError("Google Chrome / Chromium binary not found on this system.")


def profile_dir_for_slot(slot: int = 1, base_dir: Path | None = None) -> Path:
    suf = "" if slot <= 1 else f"_{slot:02d}"
    if base_dir is not None:
        p = Path(base_dir) / f"FlowProfile{suf}"
    elif IS_WIN:
        p = Path(os.path.expandvars(rf"%LOCALAPPDATA%\Google\Chrome\FlowProfile{suf}"))
    elif IS_MAC:
        p = Path.home() / "Library" / "Application Support" / "Google" / "Chrome" / f"FlowProfile{suf}"
    else:
        p = Path.home() / ".config" / f"google-chrome-flow-profile{suf}"
    p.mkdir(parents=True, exist_ok=True)
    return p


def is_cdp_alive(port: int, timeout_s: float = 1.2) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=timeout_s) as resp:
            return resp.status == 200
    except Exception:
        return False


def launch_persistent_chrome(
    config: "FlowStudioConfig",
    port: int = 9225,
    slot: int = 1,
    start_url: str = "https://flow.google.com/",
    profile_dir_override: str | Path | None = None,
) -> bool:
    """Launch a persistent Chrome instance with CDP and the Flow Studio Kit RPC extension."""
    if is_cdp_alive(port):
        return True

    exe = find_chrome_binary()
    profile_dir: Path | None = Path(profile_dir_override) if profile_dir_override else None
    effective_url = start_url
    if profile_dir is None and config.accounts_config_path.is_file():
        try:
            import json as _json

            reg_raw = _json.loads(config.accounts_config_path.read_text(encoding="utf-8-sig"))
            for acc in (reg_raw.get("accounts") or reg_raw.get("contas") or []):
                if not acc.get("active", acc.get("ativa", True)):
                    continue
                acc_port = int(acc.get("port") or acc.get("porta") or 0)
                acc_slot = int(acc.get("slot") or 0)
                if acc_port == port or acc_slot == slot:
                    if acc.get("profile_dir"):
                        profile_dir = Path(str(acc["profile_dir"]))
                    if acc.get("project_url") and start_url == "https://flow.google.com/":
                        effective_url = str(acc["project_url"])
                    break
        except Exception:
            pass
    if profile_dir is None:
        profile_dir = profile_dir_for_slot(slot=slot)
    profile_dir.mkdir(parents=True, exist_ok=True)
    ext_str = str(config.extension_dir.resolve())
    args = [
        exe,
        f"--remote-debugging-port={port}",
        "--remote-debugging-address=127.0.0.1",
        f"--remote-allow-origins=http://127.0.0.1:{port},http://localhost:{port},http://127.0.0.1:{config.studio_port},http://localhost:{config.studio_port}",
        f"--user-data-dir={profile_dir}",
        f"--load-extension={ext_str}",
        "--no-first-run",
        "--no-default-browser-check",
        "--window-size=1440,900",
        effective_url,
    ]
    if IS_WIN:
        flags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200
        )
        subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
            close_fds=True,
        )
    else:
        subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )

    for _ in range(20):
        time.sleep(0.5)
        if is_cdp_alive(port):
            return True
    return False
