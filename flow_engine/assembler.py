"""
VideoAssembler — Single-Pass Hardware-Accelerated FFmpeg Stitcher, ASS CTA/Karaoke & Forensic Scrubbing (`flow_engine/assembler.py`).
"""

from __future__ import annotations

import datetime
import json
import os
import random
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any

from flow_engine.hw import ffmpeg_h264_args, find_ffmpeg, find_ffprobe

_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def _is_image_file(path: Path) -> bool:
    return path.suffix.lower() in _IMAGE_EXTS


def _has_audio_stream(path: Path) -> bool:
    if _is_image_file(path):
        return False
    try:
        out = subprocess.check_output(
            [
                find_ffprobe(),
                "-v",
                "error",
                "-select_streams",
                "a",
                "-show_entries",
                "stream=index",
                "-of",
                "csv=p=0",
                str(path),
            ],
            text=True,
            encoding="utf-8",
            errors="replace",
        ).strip()
        return bool(out)
    except Exception:
        return False

if TYPE_CHECKING:
    from flow_engine.config import FlowStudioConfig

DEVICE_PROFILES = [
    {"make": "Apple", "model": "iPhone 16 Pro Max", "sw": "18.1.1", "tz": "-0400", "lat": 25.7617, "lon": -80.1918, "alt": 6.4},
    {"make": "Apple", "model": "iPhone 16 Pro", "sw": "18.1", "tz": "-0500", "lat": 30.2672, "lon": -97.7431, "alt": 149.0},
    {"make": "Apple", "model": "iPhone 15 Pro Max", "sw": "17.6.1", "tz": "-0500", "lat": 32.7767, "lon": -96.7970, "alt": 131.0},
    {"make": "Apple", "model": "iPhone 15 Pro", "sw": "17.5.1", "tz": "-0700", "lat": 33.4484, "lon": -112.0740, "alt": 331.0},
    {"make": "Apple", "model": "iPhone 14 Pro Max", "sw": "17.6", "tz": "-0400", "lat": 27.9506, "lon": -82.4572, "alt": 14.5},
]


def _hex_to_ass_bgr(hex_col: str) -> str:
    h = (hex_col or "#FF7A00").strip().lstrip("#")
    if len(h) != 6:
        h = "FF7A00"
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H00{b}{g}{r}".upper()


def _contrast_text_hex(bg_hex: str) -> str:
    h = (bg_hex or "#FF7A00").strip().lstrip("#")
    if len(h) != 6:
        return "#141414"
    r, g, b = int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return "#141414" if lum > 0.35 else "#FFFFFF"


def _fmt_ass_time(sec: float) -> str:
    s = max(0.0, float(sec))
    h = int(s // 3600)
    m = int((s % 3600) // 60)
    rem = s % 60
    return f"{h}:{m:02d}:{rem:05.2f}"


def _cta_geometry(tam: float = 1.0, mv_legenda: int = 265) -> dict[str, Any]:
    a = max(0.4, min(2.0, float(tam or 1.0)))
    alt = round(54 * a + 32 * a)
    seta = {"larg": round(56 * a), "alt": round(38 * a), "folga": round(12 * a)}
    mv = max(16 + seta["alt"] + seta["folga"], mv_legenda - 22 - alt)
    return {
        "tam": a,
        "fs": round(54 * a),
        "borda": round(16 * a),
        "mv": int(mv),
        "setaY": int(round(1280 - mv + round(16 * a) + seta["folga"])),
        "seta": seta,
    }


def _build_udta_atom(kv_pairs: list[tuple[str, str]]) -> bytes:
    hdlr = b"\x00\x00\x00!hdlr\x00\x00\x00\x00\x00\x00\x00\x00mdta\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"
    keys_b = bytearray()
    ilst_b = bytearray()
    for idx, (k_s, v_s) in enumerate(kv_pairs, start=1):
        kb = k_s.encode("utf-8")
        keys_b += (8 + len(kb)).to_bytes(4, "big") + b"mdta" + kb
        vb = v_s.encode("utf-8")
        data_box = (16 + len(vb)).to_bytes(4, "big") + b"data\x00\x00\x00\x01\x00\x00\x00\x00" + vb
        ilst_b += (8 + len(data_box)).to_bytes(4, "big") + idx.to_bytes(4, "big") + data_box
    keys_box = (16 + len(keys_b)).to_bytes(4, "big") + b"keys\x00\x00\x00\x00" + len(kv_pairs).to_bytes(4, "big") + bytes(keys_b)
    ilst_box = (8 + len(ilst_b)).to_bytes(4, "big") + b"ilst" + bytes(ilst_b)
    meta_payload = hdlr + keys_box + ilst_box
    meta_box = (12 + len(meta_payload)).to_bytes(4, "big") + b"meta\x00\x00\x00\x00" + meta_payload
    return (8 + len(meta_box)).to_bytes(4, "big") + b"udta" + meta_box


def _shift_moov_chunk_offsets(raw: bytearray, start: int, end: int, delta: int, mdat_pos: int) -> None:
    """Recursively update `stco` (32-bit) and `co64` (64-bit) chunk offsets inside `moov` after resizing `moov`."""
    containers = {b"trak", b"mdia", b"minf", b"stbl", b"edts", b"mvex"}
    pos = start
    while pos + 8 <= end:
        sz = int.from_bytes(raw[pos : pos + 4], "big")
        btype = bytes(raw[pos + 4 : pos + 8])
        hdr = 8
        if sz == 1:
            if pos + 16 > end:
                break
            sz = int.from_bytes(raw[pos + 8 : pos + 16], "big")
            hdr = 16
        elif sz == 0:
            sz = end - pos
        if sz < hdr or pos + sz > end:
            break
        box_end = pos + sz
        body_start = pos + hdr

        if btype in containers:
            _shift_moov_chunk_offsets(raw, body_start, box_end, delta, mdat_pos)
        elif btype == b"stco" and body_start + 8 <= box_end:
            entry_count = int.from_bytes(raw[body_start + 4 : body_start + 8], "big")
            table_start = body_start + 8
            for i in range(entry_count):
                off_pos = table_start + i * 4
                if off_pos + 4 > box_end:
                    break
                old_off = int.from_bytes(raw[off_pos : off_pos + 4], "big")
                if old_off >= mdat_pos:
                    raw[off_pos : off_pos + 4] = (old_off + delta).to_bytes(4, "big")
        elif btype == b"co64" and body_start + 8 <= box_end:
            entry_count = int.from_bytes(raw[body_start + 4 : body_start + 8], "big")
            table_start = body_start + 8
            for i in range(entry_count):
                off_pos = table_start + i * 8
                if off_pos + 8 > box_end:
                    break
                old_off = int.from_bytes(raw[off_pos : off_pos + 8], "big")
                if old_off >= mdat_pos:
                    raw[off_pos : off_pos + 8] = (old_off + delta).to_bytes(8, "big")

        pos = box_end


def _inject_udta_moov(mp4_path: Path, udta_bytes: bytes) -> None:
    raw = bytearray(mp4_path.read_bytes())
    for m in list(re.finditer(rb"Lavc[0-9]+\.[0-9]+\.[0-9]+", raw)):
        span = m.end() - m.start()
        raw[m.start() : m.end()] = (b"Lavc61.3.100" + b"\x00" * span)[:span]
    pos = 0
    moov_pos = -1
    moov_sz = 0
    mdat_pos = -1
    while pos + 8 <= len(raw):
        sz = int.from_bytes(raw[pos : pos + 4], "big")
        btype = bytes(raw[pos + 4 : pos + 8])
        if sz == 1:
            if pos + 16 > len(raw):
                break
            sz = int.from_bytes(raw[pos + 8 : pos + 16], "big")
        elif sz == 0:
            sz = len(raw) - pos
        if sz < 8:
            break
        if btype == b"moov" and moov_pos == -1:
            moov_pos = pos
            moov_sz = sz
        elif btype == b"mdat" and mdat_pos == -1:
            mdat_pos = pos
        if moov_pos != -1 and mdat_pos != -1:
            break
        pos += sz
    if moov_pos == -1:
        return
    cpos = moov_pos + 8
    udta_pos = -1
    udta_sz = 0
    while cpos + 8 <= moov_pos + moov_sz:
        csz = int.from_bytes(raw[cpos : cpos + 4], "big")
        ctype = bytes(raw[cpos + 4 : cpos + 8])
        if ctype == b"udta":
            udta_pos = cpos
            udta_sz = csz
            break
        if csz <= 0:
            break
        cpos += csz
    if udta_pos != -1:
        raw[udta_pos : udta_pos + udta_sz] = udta_bytes
        new_moov_sz = moov_sz - udta_sz + len(udta_bytes)
    else:
        ins = moov_pos + moov_sz
        raw[ins:ins] = udta_bytes
        new_moov_sz = moov_sz + len(udta_bytes)
    raw[moov_pos : moov_pos + 4] = new_moov_sz.to_bytes(4, "big")
    delta = new_moov_sz - moov_sz
    if mdat_pos != -1 and moov_pos < mdat_pos and delta != 0:
        _shift_moov_chunk_offsets(raw, moov_pos + 8, moov_pos + new_moov_sz, delta, mdat_pos)
    mp4_path.write_bytes(bytes(raw))


class VideoAssembler:
    """Single-pass GPU/CPU FFmpeg video stitcher, ASS subtitle/CTA renderer, and metadata cleaner."""

    def __init__(self, config: "FlowStudioConfig | None" = None) -> None:
        from flow_engine.config import FlowStudioConfig

        self.config = config or FlowStudioConfig.from_env()

    def generate_ass_subtitles(
        self,
        scenes: list[dict[str, Any]],
        *,
        style: str = "apenas_cta",
        words_per_block: int = 3,
        active_color_hex: str = "#22C55E",
        cta_word: str = "YES",
        cta_box_hex: str = "#FF7A00",
    ) -> str:
        est = (style or "apenas_cta").strip().lower()
        no_subs = est in ("apenas_cta", "so_cta", "cta_only", "sem_legenda", "nenhuma", "none", "off", "sem_legenda_sem_cta")
        only_cta = est in ("apenas_cta", "so_cta", "cta_only")
        sv = _cta_geometry()
        box_ass = _hex_to_ass_bgr(cta_box_hex)
        txt_ass = _hex_to_ass_bgr(_contrast_text_hex(cta_box_hex))
        cor_ass = _hex_to_ass_bgr(active_color_hex) + "&"

        header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 720
PlayResY: 1280
ScaledBorderAndShadow: yes
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Leg,Poppins Bold,62,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,6,1,2,40,40,265,1
Style: Uma,Poppins Black,132,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,10,0,2,30,30,265,1
Style: Cmd,Anton,88,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,1,0,1,7,0,2,50,50,300,1
Style: Board,Poppins Bold,44,&H00FFFFFF,&H00FFFFFF,&H00000000,&H78000000,0,0,0,0,100,100,0,0,3,14,0,8,50,50,150,1
Style: Cta,Anton,{sv['fs']},{txt_ass},{txt_ass},{box_ass},&H00000000,0,0,0,0,100,100,1,0,3,{sv['borda']},0,2,60,60,{sv['mv']},1
Style: Seta,Anton,20,{box_ass},{box_ass},&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1
"""
        style_map = {"legenda": "Leg", "karaoke": "Leg", "uma": "Uma", "comando": "Cmd", "cartaz": "Board"}
        style_name = style_map.get(est, "Leg")
        events: list[str] = [
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
        pal_up = re.sub(r"[^A-Z0-9ÁÉÍÓÚÜÑ ]+", "", (cta_word or "YES").strip().upper()) or "YES"
        pal_up = re.sub(r"\s+", " ", pal_up).strip()
        t_cursor = 0.0

        for idx_c, c in enumerate(scenes):
            dur_c = float(c.get("duracao") or c.get("duration") or 5.5)
            fala_raw = str(c.get("fala") or c.get("speech") or "").strip()
            words = [re.sub(r"^[^A-Za-z0-9ÁÉÍÓÚÜÑáéíóúüñ]+|[^A-Za-z0-9ÁÉÍÓÚÜÑáéíóúüñ]+$", "", w).upper() for w in fala_raw.split()]
            words = [w for w in words if w]
            total_chars = sum(len(w) + 1 for w in words) or 1
            dur_util = max(0.5, dur_c - 0.15)
            word_times: list[tuple[float, float]] = []
            tw = t_cursor
            for w in words:
                tn = tw + ((len(w) + 1) / total_chars) * dur_util
                word_times.append((tw, tn))
                tw = tn
            if word_times:
                word_times[-1] = (word_times[-1][0], max(word_times[-1][0] + 0.05, t_cursor + dur_c))

            if words and not no_subs:
                n_blk = max(1, int(words_per_block or 3))
                for k0 in range(0, len(words), n_blk):
                    grp = words[k0 : k0 + n_blk]
                    for active_i in range(len(grp)):
                        t0, t1 = word_times[k0 + active_i]
                        parts = [
                            f"{{\\c{cor_ass}}}{wt}{{\\c&H00FFFFFF&}}" if (j == active_i and est in ("karaoke", "legenda")) else wt
                            for j, wt in enumerate(grp)
                        ]
                        events.append(f"Dialogue: 1,{_fmt_ass_time(t0)},{_fmt_ass_time(t1)},{style_name},,0,0,0,,{' '.join(parts)}")

            no_cta_styles = ("sem_legenda", "nenhuma", "none", "off", "sem_legenda_sem_cta")
            show_cta = bool(cta_word) and (only_cta or est not in no_cta_styles)
            if idx_c == len(scenes) - 1 and show_cta:
                cta_t0 = max(t_cursor, t_cursor + dur_c - 4.0)
                cta_t1 = t_cursor + dur_c
                if cta_t1 > cta_t0 + 0.05:
                    n_ms = round((cta_t1 - cta_t0) * 1000)
                    s_ms = 417
                    anim = "{\\fad(80,0)\\fscx0\\fscy0\\t(0,180,\\fscx108\\fscy108)\\t(180,360,\\fscx100\\fscy100)"
                    g_ms = 600
                    while g_ms + s_ms <= n_ms:
                        anim += f"\\t({g_ms},{g_ms+s_ms},\\fscx103.5\\fscy103.5)\\t({g_ms+s_ms},{min(n_ms, g_ms+2*s_ms)},\\fscx96.5\\fscy96.5)"
                        g_ms += 2 * s_ms
                    texto_cta = pal_up if pal_up.startswith(("COMMENT ", "COMENTA ", "CLICK ", "PINNED ", "CHECK ")) else f"COMMENT {pal_up}"
                    if len(texto_cta) > 13:
                        anim += f"\\fs{max(38, round(sv['fs'] * 13.0 / len(texto_cta)))}"
                    anim += "}"
                    events.append(f"Dialogue: 2,{_fmt_ass_time(cta_t0)},{_fmt_ass_time(cta_t1)},Cta,,0,0,0,,{anim}{texto_cta}")

                    lw, lh = sv["seta"]["larg"], sv["seta"]["alt"]
                    vec = f"m 0 0 l {lw} 0 l {round(lw/2)} {lh}"
                    fb = round(12 * sv["tam"])
                    xh = round(lh / 2)
                    gs = 0
                    while gs < n_ms:
                        vt0 = cta_t0 + gs / 1000.0
                        ht1 = min(cta_t1, cta_t0 + (gs + s_ms) / 1000.0)
                        even = (gs // s_ms) % 2 == 0
                        ya = sv["setaY"] + xh + (0 if even else fb)
                        ye = sv["setaY"] + xh + (fb if even else 0)
                        events.append(f"Dialogue: 2,{_fmt_ass_time(vt0)},{_fmt_ass_time(ht1)},Seta,,0,0,0,,{{\\an5\\move(360,{ya},360,{ye})\\p1}}{vec}{{\\p0}}")
                        gs += s_ms

            t_cursor += dur_c

        return header.rstrip() + "\n\n" + "\n".join(events) + "\n"

    def polish_mp4_metadata(self, mp4_path: Path, seed_idx: int = 1) -> Path:
        """Strip SEI/C2PA/Veo traces (`filter_units=remove_types=6`) and inject clean polymorphic device metadata."""
        if not mp4_path.exists():
            return mp4_path
        tmp_dir = Path(tempfile.gettempdir()) / "flow_studio_forensic_tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp_out = tmp_dir / f"clean_{seed_idx}_{os.getpid()}_{mp4_path.name}"
        rng = random.Random(f"{mp4_path.name}_{seed_idx}")
        dev = DEVICE_PROFILES[(seed_idx + rng.randint(0, 99)) % len(DEVICE_PROFILES)]
        now_utc = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=rng.randint(5, 180))
        iso_utc = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        lat = dev["lat"] + rng.uniform(-0.02, 0.02)
        lon = dev["lon"] + rng.uniform(-0.02, 0.02)

        proc = subprocess.run(
            [
                find_ffmpeg(),
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(mp4_path),
                "-c:v",
                "copy",
                "-c:a",
                "copy",
                "-bsf:v",
                "filter_units=remove_types=6",
                "-map_metadata",
                "-1",
                "-metadata",
                f"creation_time={iso_utc}",
                "-movflags",
                "+faststart",
                str(tmp_out),
            ],
            capture_output=True,
            check=False,
        )
        if proc.returncode == 0 and tmp_out.exists() and tmp_out.stat().st_size > 10_000:
            kv = [
                ("com.apple.quicktime.make", dev["make"]),
                ("com.apple.quicktime.model", dev["model"]),
                ("com.apple.quicktime.software", dev["sw"]),
                ("com.apple.quicktime.creationdate", now_utc.strftime("%Y-%m-%dT%H:%M:%S") + dev["tz"]),
                ("com.apple.quicktime.location.ISO6709", f"{lat:+.4f}{lon:+.4f}+{dev['alt']:.1f}/"),
                ("com.apple.quicktime.artwork", json.dumps({"app": "mobile_capture", "uid": str(uuid.uuid4()), "is_use_ai_video_generation": 0})),
            ]
            try:
                _inject_udta_moov(tmp_out, _build_udta_atom(kv))
            except Exception:
                pass
            shutil.move(str(tmp_out), str(mp4_path))
        return mp4_path

    def assemble_single_pass(
        self,
        clips: list[Path],
        scenes_meta: list[dict[str, Any]],
        output_path: Path,
        *,
        work_dir: Path | None = None,
        subtitle_style: str = "apenas_cta",
        cta_word: str = "YES",
        forensic_clean: bool = True,
        apply_sensor_entropy: bool = True,
    ) -> Path:
        """
        Single-pass FFmpeg stitch (`h264_nvenc` / `h264_videotoolbox` / `libx264`):
        - Trims each clip (`-ss / -t`), normalizes 720x1280 30fps, concatenates video + audio,
          burns optional ASS CTA/karaoke, strips metadata, and optionally polishes MP4 atoms.
        """
        if not clips:
            raise ValueError("clips list cannot be empty")
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        wdir = Path(work_dir) if work_dir else (out.parent / f"_work_{out.stem}")
        wdir.mkdir(parents=True, exist_ok=True)

        paleta_cta = ["#FF7A00", "#22C55E", "#FFC400"]
        cor_balao = paleta_cta[sum(ord(ch) for ch in out.stem) % len(paleta_cta)]
        cor_ativa = "#22C55E" if cor_balao != "#22C55E" else "#FF7A00"

        est_norm = (subtitle_style or "none").strip().lower()
        burn_ass = est_norm not in ("sem_legenda", "nenhuma", "none", "off", "sem_legenda_sem_cta")
        ass_filter = ""
        if burn_ass:
            ass_str = self.generate_ass_subtitles(
                scenes_meta,
                style=subtitle_style,
                cta_word=cta_word,
                active_color_hex=cor_ativa,
                cta_box_hex=cor_balao,
            )
            ass_file = wdir / f"{out.stem}.ass"
            ass_file.write_text(ass_str, encoding="utf-8")
            fonts_dir = self.config.fonts_dir
            ass_filter = f"ass={ass_file.name}"
            if fonts_dir.is_dir():
                fonts_rel = os.path.relpath(fonts_dir, wdir).replace("\\", "/")
                ass_filter += f":fontsdir={fonts_rel}"

        inputs_cmd: list[str] = []
        filter_parts: list[str] = []
        concat_streams: list[str] = []
        for idx, clip in enumerate(clips):
            clip_p = Path(clip).resolve()
            cm = scenes_meta[idx] if idx < len(scenes_meta) else {}
            t_ini = float(cm.get("trim_start") or 0.0)
            t_dur = float(cm.get("duracao") or cm.get("duration") or 5.5)
            inputs_cmd.extend(["-ss", f"{t_ini:.3f}", "-t", f"{t_dur:.3f}", "-i", str(clip_p)])
            filter_parts.append(
                f"[{idx}:v]scale=720:1280:force_original_aspect_ratio=decrease,"
                f"pad=720:1280:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps=30,format=yuv420p,setpts=PTS-STARTPTS[v{idx}];"
            )
            if _has_audio_stream(clip_p):
                filter_parts.append(f"[{idx}:a]aresample=48000,asetpts=PTS-STARTPTS[a{idx}];")
            else:
                filter_parts.append(f"anullsrc=r=48000:cl=stereo:d={t_dur:.3f}[a{idx}];")
            concat_streams.append(f"[v{idx}][a{idx}]")

        n_c = len(clips)
        v_chain_items = [x for x in (ass_filter, "noise=alls=2:allf=t+u" if apply_sensor_entropy else "") if x]
        v_post = ",".join(v_chain_items) if v_chain_items else "null"

        fcomplex = (
            "".join(filter_parts)
            + "".join(concat_streams)
            + f"concat=n={n_c}:v=1:a=1[vc][ac];"
            + f"[vc]{v_post}[vout];"
            + "[ac]volume=2.0dB,alimiter=limit=0.96[aout]"
        )

        ff_bin = find_ffmpeg()
        cmd_hw = [
            ff_bin,
            "-nostdin",
            "-y",
            "-loglevel",
            "error",
            *inputs_cmd,
            "-filter_complex",
            fcomplex,
            "-map",
            "[vout]",
            "-map",
            "[aout]",
            *ffmpeg_h264_args(bitrate="2.4M", maxrate="3.4M", bufsize="5M", cq=23),
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-map_metadata",
            "-1",
            "-fflags",
            "+bitexact",
            "-movflags",
            "+faststart",
            str(out.resolve()),
        ]
        proc = subprocess.run(cmd_hw, cwd=str(wdir), capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            # Software fallback without font/HW dependency issues
            cmd_cpu = [
                ff_bin,
                "-nostdin",
                "-y",
                "-loglevel",
                "error",
                *inputs_cmd,
                "-filter_complex",
                fcomplex,
                "-map",
                "[vout]",
                "-map",
                "[aout]",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "23",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-map_metadata",
                "-1",
                "-fflags",
                "+bitexact",
                "-movflags",
                "+faststart",
                str(out.resolve()),
            ]
            subprocess.run(cmd_cpu, cwd=str(wdir), check=True)

        if forensic_clean and out.exists():
            self.polish_mp4_metadata(out, seed_idx=abs(hash(out.stem)) % 1000)

        return out

    def compose_scene_layout(
        self,
        primary_path: Path | str,
        secondary_path: Path | str | None,
        output_path: Path | str,
        *,
        layout: str = "split_vertical",
        audio_source: str = "primary",
        pip_position: str = "bottom_right",
        duration_s: float = 6.0,
        primary_trim_start: float = 0.0,
        secondary_trim_start: float = 0.0,
    ) -> Path:
        """
        Compose a 720x1280 30fps scene from 1 or 2 sources (video clips or static images):
        - `fullscreen`: primary normalized to 720x1280
        - `split_vertical`: primary (top 720x640) + secondary (bottom 720x640) via vstack
        - `split_horizontal`: primary (left 360x1280) + secondary (right 360x1280) via hstack
        - `pip`: primary (720x1280 background) + secondary (260x460 floating overlay)
        Handles static images (`-loop 1`) and silent clips (`anullsrc`) automatically.
        """
        p1 = Path(primary_path).resolve()
        if not p1.is_file():
            raise FileNotFoundError(f"Primary media not found: {p1}")
        out = Path(output_path).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        dur = max(0.3, float(duration_s or 6.0))
        lay = (layout or "fullscreen").strip().lower()
        p2 = Path(secondary_path).resolve() if secondary_path else None
        if lay != "fullscreen" and (p2 is None or not p2.is_file()):
            lay = "fullscreen"

        inputs: list[str] = []
        if _is_image_file(p1):
            inputs.extend(["-loop", "1", "-t", f"{dur:.3f}", "-i", str(p1)])
        else:
            if primary_trim_start > 0:
                inputs.extend(["-ss", f"{primary_trim_start:.3f}"])
            inputs.extend(["-t", f"{dur:.3f}", "-i", str(p1)])

        if lay != "fullscreen" and p2 is not None:
            if _is_image_file(p2):
                inputs.extend(["-loop", "1", "-t", f"{dur:.3f}", "-i", str(p2)])
            else:
                if secondary_trim_start > 0:
                    inputs.extend(["-ss", f"{secondary_trim_start:.3f}"])
                inputs.extend(["-t", f"{dur:.3f}", "-i", str(p2)])

        filters: list[str] = []
        if lay == "split_vertical":
            filters.append("[0:v]scale=720:640:force_original_aspect_ratio=increase,crop=720:640,setsar=1,fps=30,format=yuv420p[v0]")
            filters.append("[1:v]scale=720:640:force_original_aspect_ratio=increase,crop=720:640,setsar=1,fps=30,format=yuv420p[v1]")
            filters.append("[v0][v1]vstack=inputs=2[vout]")
        elif lay == "split_horizontal":
            filters.append("[0:v]scale=360:1280:force_original_aspect_ratio=increase,crop=360:1280,setsar=1,fps=30,format=yuv420p[v0]")
            filters.append("[1:v]scale=360:1280:force_original_aspect_ratio=increase,crop=360:1280,setsar=1,fps=30,format=yuv420p[v1]")
            filters.append("[v0][v1]hstack=inputs=2[vout]")
        elif lay == "pip":
            pos_map = {
                "top_right": "x=W-w-24:y=24",
                "top_left": "x=24:y=24",
                "bottom_right": "x=W-w-24:y=H-h-24",
                "bottom_left": "x=24:y=H-h-24",
            }
            xy = pos_map.get((pip_position or "bottom_right").lower(), "x=W-w-24:y=H-h-24")
            filters.append("[0:v]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,setsar=1,fps=30,format=yuv420p[vbg]")
            filters.append("[1:v]scale=260:460:force_original_aspect_ratio=increase,crop=260:460,setsar=1,fps=30,format=yuv420p[vpip]")
            filters.append(f"[vbg][vpip]overlay={xy}:shortest=1[vout]")
        else:
            filters.append("[0:v]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,setsar=1,fps=30,format=yuv420p[vout]")

        has_a1 = _has_audio_stream(p1)
        has_a2 = bool(lay != "fullscreen" and p2 is not None and _has_audio_stream(p2))
        a_src = (audio_source or "primary").strip().lower()
        if lay == "fullscreen":
            a_src = "primary"

        if a_src == "secondary" and lay != "fullscreen":
            if has_a2:
                filters.append(f"[1:a]aresample=48000,apad,atrim=0:{dur:.3f},asetpts=PTS-STARTPTS[aout]")
            else:
                filters.append(f"anullsrc=r=48000:cl=stereo:d={dur:.3f}[aout]")
        elif a_src == "mix" and lay != "fullscreen":
            if has_a1 and has_a2:
                filters.append(f"[0:a]aresample=48000,apad,atrim=0:{dur:.3f},asetpts=PTS-STARTPTS[a0]")
                filters.append(f"[1:a]aresample=48000,apad,atrim=0:{dur:.3f},asetpts=PTS-STARTPTS[a1]")
                filters.append("[a0][a1]amix=inputs=2:duration=first:dropout_transition=0[aout]")
            elif has_a1:
                filters.append(f"[0:a]aresample=48000,apad,atrim=0:{dur:.3f},asetpts=PTS-STARTPTS[aout]")
            elif has_a2:
                filters.append(f"[1:a]aresample=48000,apad,atrim=0:{dur:.3f},asetpts=PTS-STARTPTS[aout]")
            else:
                filters.append(f"anullsrc=r=48000:cl=stereo:d={dur:.3f}[aout]")
        else:
            if has_a1:
                filters.append(f"[0:a]aresample=48000,apad,atrim=0:{dur:.3f},asetpts=PTS-STARTPTS[aout]")
            else:
                filters.append(f"anullsrc=r=48000:cl=stereo:d={dur:.3f}[aout]")

        ff_bin = find_ffmpeg()
        fcomplex = ";".join(filters)
        cmd_hw = [
            ff_bin,
            "-nostdin",
            "-y",
            "-loglevel",
            "error",
            *inputs,
            "-filter_complex",
            fcomplex,
            "-map",
            "[vout]",
            "-map",
            "[aout]",
            "-t",
            f"{dur:.3f}",
            *ffmpeg_h264_args(bitrate="2.4M", maxrate="3.4M", bufsize="5M", cq=23),
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            str(out),
        ]
        proc = subprocess.run(cmd_hw, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            cmd_cpu = [
                ff_bin,
                "-nostdin",
                "-y",
                "-loglevel",
                "error",
                *inputs,
                "-filter_complex",
                fcomplex,
                "-map",
                "[vout]",
                "-map",
                "[aout]",
                "-t",
                f"{dur:.3f}",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "23",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-movflags",
                "+faststart",
                str(out),
            ]
            subprocess.run(cmd_cpu, check=True)
        return out
