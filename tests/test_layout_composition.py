"""Real FFmpeg tests for multi-slot scene composition (split_vertical, split_horizontal, pip) and BatchRunner clip/image routing."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from flow_engine import BatchRunner, FlowStudioConfig, VideoAssembler
from flow_engine.hw import find_ffmpeg, find_ffprobe


def _make_sample_clip(ffmpeg_bin: str, out_path: Path, color: str, freq: int, duration: float = 1.5, with_audio: bool = True) -> None:
    cmd = [
        ffmpeg_bin,
        "-y",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:s=480x854:rate=30:duration={duration}",
    ]
    if with_audio:
        cmd.extend(["-f", "lavfi", "-i", f"sine=frequency={freq}:duration={duration}"])
    cmd.extend(["-c:v", "libx264", "-pix_fmt", "yuv420p"])
    if with_audio:
        cmd.extend(["-c:a", "aac"])
    cmd.extend(["-movflags", "+faststart", str(out_path)])
    subprocess.run(cmd, check=True)


def _make_sample_image(ffmpeg_bin: str, out_path: Path, color: str = "orange") -> None:
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s=480x640:d=0.1",
            "-frames:v",
            "1",
            str(out_path),
        ],
        check=True,
    )


def _assert_valid_720x1280_mp4(ffmpeg_bin: str, ffprobe_bin: str, mp4_path: Path) -> None:
    assert mp4_path.is_file() and mp4_path.stat().st_size > 5000
    probe = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,width,height",
            "-of",
            "json",
            str(mp4_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert probe.stderr.strip() == ""
    streams = json.loads(probe.stdout)["streams"]
    v_stream = next(s for s in streams if s["codec_type"] == "video")
    a_stream = next((s for s in streams if s["codec_type"] == "audio"), None)
    assert int(v_stream["width"]) == 720
    assert int(v_stream["height"]) == 1280
    assert a_stream is not None

    dec = subprocess.run([ffmpeg_bin, "-v", "error", "-i", str(mp4_path), "-f", "null", "-"], capture_output=True, text=True, check=False)
    assert dec.returncode == 0
    assert dec.stderr.strip() == ""


def test_compose_scene_layouts_split_vertical_horizontal_and_pip(tmp_path: Path) -> None:
    ffmpeg_bin = find_ffmpeg()
    ffprobe_bin = find_ffprobe()
    if not (shutil.which(ffmpeg_bin) or Path(ffmpeg_bin).is_file()):
        return

    clip_a = tmp_path / "clip_a.mp4"
    clip_b = tmp_path / "clip_b_silent.mp4"
    img_b = tmp_path / "img_b.png"
    _make_sample_clip(ffmpeg_bin, clip_a, "blue", freq=440, duration=1.5, with_audio=True)
    _make_sample_clip(ffmpeg_bin, clip_b, "green", freq=660, duration=1.5, with_audio=False)
    _make_sample_image(ffmpeg_bin, img_b, "orange")

    cfg = FlowStudioConfig(data_dir=tmp_path / "data", output_dir=tmp_path / "out")
    asm = VideoAssembler(cfg)

    out_sv = tmp_path / "split_vertical.mp4"
    asm.compose_scene_layout(clip_a, clip_b, out_sv, layout="split_vertical", audio_source="primary", duration_s=1.2)
    _assert_valid_720x1280_mp4(ffmpeg_bin, ffprobe_bin, out_sv)

    out_sh = tmp_path / "split_horizontal.mp4"
    asm.compose_scene_layout(clip_a, img_b, out_sh, layout="split_horizontal", audio_source="mix", duration_s=1.2)
    _assert_valid_720x1280_mp4(ffmpeg_bin, ffprobe_bin, out_sh)

    out_pip = tmp_path / "pip.mp4"
    asm.compose_scene_layout(clip_a, clip_b, out_pip, layout="pip", audio_source="secondary", pip_position="top_left", duration_s=1.2)
    _assert_valid_720x1280_mp4(ffmpeg_bin, ffprobe_bin, out_pip)


def test_runner_composes_clip_plus_image_without_flow_calls(tmp_path: Path, monkeypatch) -> None:
    ffmpeg_bin = find_ffmpeg()
    ffprobe_bin = find_ffprobe()
    if not (shutil.which(ffmpeg_bin) or Path(ffmpeg_bin).is_file()):
        return

    clip_a = tmp_path / "viral_top.mp4"
    img_b = tmp_path / "product_bottom.png"
    _make_sample_clip(ffmpeg_bin, clip_a, "purple", freq=520, duration=1.5, with_audio=True)
    _make_sample_image(ffmpeg_bin, img_b, "yellow")

    monkeypatch.setenv("FLOW_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("FLOW_OUTPUT_DIR", str(tmp_path / "outputs"))
    cfg = FlowStudioConfig.from_env()
    runner = BatchRunner(cfg)

    # Prove Flow API is NOT called for clip + image slots
    monkeypatch.setattr(runner.client, "generate_image", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("Should not call Flow generate_image")))
    monkeypatch.setattr(runner.client, "generate_video", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("Should not call Flow generate_video")))

    recipe = {
        "format_id": "MASHUP_SPLIT_TEST",
        "preserve_exact_copy": True,
        "cta_word": "YES",
        "subtitle_style": "apenas_cta",
        "scenes": [
            {
                "index": 0,
                "layout": "split_vertical",
                "primary_source_type": "clip",
                "primary_media_path": str(clip_a),
                "primary_trim_start": 0.0,
                "primary_duration_s": 1.2,
                "audio_source": "primary",
                "speech": "Check this out",
                "secondary_slot": {
                    "source_type": "image",
                    "media_path": str(img_b),
                    "duration_s": 1.2,
                },
            }
        ],
    }

    job = runner.run_pilots(recipe, count=1, dry_run=False)
    assert job.status == "completed", job.error
    assert job.completed_count == 1
    out_mp4 = Path(job.results[0].output_path)
    _assert_valid_720x1280_mp4(ffmpeg_bin, ffprobe_bin, out_mp4)
