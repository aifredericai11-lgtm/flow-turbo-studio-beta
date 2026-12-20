"""
Phonetic speech alignment & zero-encode cut calculator (`flow_engine/audio_cut.py`).

Uses `faster-whisper` (CUDA float16 or CPU int8) when available, with a fast
FFmpeg `silencedetect` fallback so tests and CPU-only machines work seamlessly.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import threading
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from flow_engine.hw import find_ffmpeg, find_ffprobe

_MODEL_CACHE: dict[str, tuple[Any, str]] = {}
_TRANSCRIPTION_CACHE: dict[str, dict[str, Any]] = {}
_WHISPER_LOCK = threading.Lock()


def _configure_cuda_dlls() -> None:
    try:
        import torch

        torch_lib = os.path.join(os.path.dirname(torch.__file__), "lib")
        if os.path.isdir(torch_lib):
            if hasattr(os, "add_dll_directory"):
                os.add_dll_directory(torch_lib)
            if torch_lib not in os.environ.get("PATH", ""):
                os.environ["PATH"] = torch_lib + os.pathsep + os.environ.get("PATH", "")
    except Exception:
        pass


def normalize_speech_tokens(text: str) -> list[str]:
    clean = unicodedata.normalize("NFKD", str(text or "").casefold())
    clean = "".join(c for c in clean if not unicodedata.combining(c))
    return re.findall(r"[a-z0-9']+", clean)


def get_media_duration(video_path: Path) -> float:
    out = subprocess.check_output(
        [
            find_ffprobe(),
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ],
        text=True,
        encoding="utf-8",
        errors="replace",
    ).strip()
    return float(out or 0.0)


def load_whisper(model_name: str = "small") -> tuple[Any, str]:
    with _WHISPER_LOCK:
        _configure_cuda_dlls()
        if model_name in _MODEL_CACHE:
            return _MODEL_CACHE[model_name]

        from faster_whisper import WhisperModel

        for device, compute_type in (("cuda", "float16"), ("cpu", "int8")):
            try:
                model = WhisperModel(model_name, device=device, compute_type=compute_type, num_workers=4)
                _MODEL_CACHE[model_name] = (model, device)
                return model, device
            except Exception:
                continue
        raise RuntimeError("Unable to initialize faster-whisper on CUDA or CPU.")


def _quick_file_hash(video_path: Path, model_name: str) -> str:
    st = video_path.stat()
    h = hashlib.sha1()
    h.update(f"{model_name}:{st.st_size}:".encode("utf-8"))
    with video_path.open("rb") as fh:
        h.update(fh.read(65536))
    return h.hexdigest()


def transcribe_words(video_path: Path, model_name: str = "small") -> dict[str, Any]:
    key = _quick_file_hash(video_path, model_name)
    if key in _TRANSCRIPTION_CACHE:
        return _TRANSCRIPTION_CACHE[key]

    dur = get_media_duration(video_path)
    try:
        model, device = load_whisper(model_name)
        segments_gen, info = model.transcribe(
            str(video_path),
            beam_size=1,
            word_timestamps=True,
            vad_filter=True,
        )
        words: list[dict[str, Any]] = []
        for seg in segments_gen:
            for w in seg.words or []:
                txt = w.word.strip()
                if txt:
                    words.append(
                        {
                            "palavra": txt,
                            "inicio": round(float(w.start), 3),
                            "fim": round(float(w.end), 3),
                        }
                    )
        full_text = " ".join(p["palavra"] for p in words)
        start_s = words[0]["inicio"] if words else 0.0
        end_s = words[-1]["fim"] if words else dur
        res = {
            "ok": True,
            "idioma": getattr(info, "language", "en"),
            "dispositivo": device,
            "duracao_video_s": round(dur, 3),
            "total_palavras": len(words),
            "inicio_fala_s": round(start_s, 3),
            "fim_fala_s": round(end_s, 3),
            "texto": full_text,
            "palavras": words,
        }
        _TRANSCRIPTION_CACHE[key] = res
        return res
    except Exception as exc:
        return {
            "ok": False,
            "erro": str(exc),
            "duracao_video_s": round(dur, 3),
            "total_palavras": 0,
            "inicio_fala_s": 0.0,
            "fim_fala_s": round(dur, 3),
            "texto": "",
            "palavras": [],
        }


def detect_acoustic_silences(
    video_path: Path,
    duration_s: float,
    noise_db: str = "-30dB",
    min_dur_s: float = 0.13,
) -> list[tuple[float, float]]:
    proc = subprocess.run(
        [
            find_ffmpeg(),
            "-i",
            str(video_path),
            "-af",
            f"silencedetect=noise={noise_db}:d={min_dur_s:.2f}",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    stderr = proc.stderr or ""
    starts = [float(x) for x in re.findall(r"silence_start:\s*([0-9.]+)", stderr)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*([0-9.]+)", stderr)]
    intervals: list[tuple[float, float]] = []
    for idx, s in enumerate(starts):
        e = ends[idx] if idx < len(ends) else duration_s
        if e > s:
            intervals.append((round(s, 3), round(e, 3)))
    return intervals


def compare_speech(expected: str, transcribed: str, threshold: float = 0.88) -> dict[str, Any]:
    ped = normalize_speech_tokens(expected)
    ouv = normalize_speech_tokens(transcribed)
    matcher = SequenceMatcher(None, ped, ouv)
    sim_tok = round(matcher.ratio(), 3)
    sim_chr = round(SequenceMatcher(None, " ".join(ped), " ".join(ouv)).ratio(), 3)
    precision = max(sim_tok, sim_chr)
    last_ok = bool(ped and ouv and SequenceMatcher(None, ped[-1], ouv[-1]).ratio() >= 0.75)
    return {
        "precision": precision,
        "last_word_intact": last_ok,
        "passed": bool(precision >= threshold and last_ok),
    }


def compute_phonetic_trim(
    video_path: Path,
    expected_speech: str,
    pad_start_s: float = 0.04,
    pad_end_s: float = 0.24,
    model_name: str = "small",
) -> dict[str, Any]:
    """
    Compute exact `(trim_start, duration_final_s)` and shifted word timestamps
    without re-encoding intermediate clips.
    """
    trans = transcribe_words(video_path, model_name=model_name)
    dur_raw = float(trans.get("duracao_video_s") or 8.0)
    words_heard = trans.get("palavras") or []
    tokens_expected = normalize_speech_tokens(expected_speech)

    if not words_heard or not tokens_expected:
        silences = detect_acoustic_silences(video_path, dur_raw)
        trim_start = 0.0
        trim_end = dur_raw
        if silences and silences[0][0] <= 0.08:
            trim_start = max(0.0, silences[0][1] - pad_start_s)
        if silences and dur_raw - silences[-1][1] <= 0.30 and silences[-1][0] > trim_start + 1.5:
            trim_end = min(dur_raw, silences[-1][0] + pad_end_s)
        return {
            "ok": False,
            "trim_start": round(trim_start, 3),
            "trim_end": round(trim_end, 3),
            "duracao_final_s": round(max(1.5, trim_end - trim_start), 3),
            "texto_transcrito": str(trans.get("texto") or ""),
            "palavras_alinhadas": [],
        }

    idx_exp = 0
    last_end = float(words_heard[-1]["fim"])
    last_word_idx = len(words_heard) - 1

    for i_w, w_obj in enumerate(words_heard):
        toks = normalize_speech_tokens(str(w_obj.get("palavra", "")))
        if not toks:
            continue
        tok = toks[0]
        for lookahead in range(idx_exp, min(len(tokens_expected), idx_exp + 8)):
            if tok == tokens_expected[lookahead] or (
                len(tok) >= 4 and tok[:4] == tokens_expected[lookahead][:4]
            ):
                idx_exp = lookahead + 1
                last_end = float(w_obj.get("fim", last_end))
                last_word_idx = i_w
                break

    if idx_exp < max(1, len(tokens_expected) - 2):
        last_end = float(words_heard[-1]["fim"])
        last_word_idx = len(words_heard) - 1

    first_start = max(0.0, float(words_heard[0].get("inicio", 0.0)) - pad_start_s)
    trim_start = round(first_start if first_start > 0.12 else 0.01, 3)
    trim_end = round(min(dur_raw, last_end + pad_end_s), 3)
    dur_final = max(1.8, round(trim_end - trim_start, 3))

    aligned = [
        [
            str(p.get("palavra", "")).strip(),
            round(max(0.0, float(p.get("inicio", 0.0)) - trim_start), 2),
            round(max(0.05, float(p.get("fim", 0.0)) - trim_start), 2),
        ]
        for p in words_heard[: last_word_idx + 1]
    ]
    return {
        "ok": True,
        "trim_start": trim_start,
        "trim_end": trim_end,
        "duracao_final_s": dur_final,
        "texto_transcrito": str(trans.get("texto") or ""),
        "palavras_alinhadas": aligned,
    }
