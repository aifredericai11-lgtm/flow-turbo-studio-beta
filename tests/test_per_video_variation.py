"""Tests for per-video avatar/wardrobe/room diversity, zero burned subtitles, and ZerumQueueAdapter."""

from __future__ import annotations

import json
from pathlib import Path

from adapters.zerum_queue import ZerumQueueAdapter, stage_verified_video
from brainstorm.compiler import materialize_recipe_variant
from flow_engine import BatchRunner, FlowStudioConfig, VideoAssembler

RECIPES_DIR = Path(__file__).resolve().parent.parent / "recipes"

RECENT_RECIPES = [
    "us_ed_ed56_149k.json",
    "de_ed_nat56_149k.json",
    "us_ed_ed52_bathroom.json",
    "de_ed_nat52_bathroom.json",
    "us_wl_sod20_meia_wellness.json",
    "us_wl_sod24_sapato.json",
    "de_wl_dewl26_meltpeak.json",
    "warmup_novela_microdrama_ia.json",
]

BANNED_WL_WORDS = (
    "bloated",
    "bloating",
    "swelling",
    "water weight",
    "fluid retention",
    "stuck waste",
    "gut buildup",
    "constipation",
    "laxative",
)


def test_all_recent_recipes_load_with_zero_subs_and_unique_slots() -> None:
    for fname in RECENT_RECIPES:
        p = RECIPES_DIR / fname
        assert p.is_file(), f"Missing recipe {fname}"
        raw = json.loads(p.read_text(encoding="utf-8"))
        assert raw["subtitle_style"] == "none"
        assert raw["video_model"] == "veo_3_1_i2v_lite_low_priority"
        assert raw.get("use_start_end_frames") is True

        v0, ctx0 = materialize_recipe_variant(raw, slot_index=0)
        v1, ctx1 = materialize_recipe_variant(raw, slot_index=1)
        v2, ctx2 = materialize_recipe_variant(raw, slot_index=2)

        # Scene 0 must NEVER have shared guide_c1 refs and must differ across every slot
        assert v0["scenes"][0]["reference_image_paths"] == []
        assert v1["scenes"][0]["reference_image_paths"] == []
        p0 = v0["scenes"][0]["image_prompt"]
        p1 = v1["scenes"][0]["image_prompt"]
        p2 = v2["scenes"][0]["image_prompt"]
        assert "{var_" not in p0 and "{var_" not in p1 and "{var_" not in p2
        for sc in v0["scenes"]:
            assert "{var_" not in (sc.get("end_image_prompt") or "")
        assert len({p0, p1, p2}) == 3, f"Duplicate Scene 0 image_prompt in {fname}"

        # WL recipes must have ZERO banned Sodatide gut/water-weight terms
        if "us_wl_" in fname:
            all_speech = " ".join(sc["speech"].lower() for sc in v0["scenes"])
            for bw in BANNED_WL_WORDS:
                assert bw not in all_speech, f"Banned word '{bw}' found in {fname}"
            assert "comment yes" in all_speech


def test_ed56_slot0_has_bald_bearded_man_and_clothed_woman() -> None:
    raw = json.loads((RECIPES_DIR / "us_ed_ed56_149k.json").read_text(encoding="utf-8"))
    v0, _ = materialize_recipe_variant(raw, slot_index=0)
    v1, _ = materialize_recipe_variant(raw, slot_index=1)
    assert "bald" in v0["scenes"][0]["image_prompt"].lower()
    assert "beard" in v0["scenes"][0]["image_prompt"].lower()
    assert "black man" in v1["scenes"][0]["image_prompt"].lower()
    assert "zero bare legs" in v0["scenes"][0]["image_prompt"].lower()
    assert "zero bare chest" in v0["scenes"][0]["image_prompt"].lower()


def test_assembler_none_style_burns_zero_subtitles_and_zero_cta(tmp_path: Path) -> None:
    cfg = FlowStudioConfig(data_dir=tmp_path / "data", output_dir=tmp_path / "out")
    asm = VideoAssembler(cfg)
    ass_txt = asm.generate_ass_subtitles(
        [{"duracao": 5.0, "fala": "Hello world"}, {"duracao": 5.0, "fala": "Comment yes"}],
        style="none",
        cta_word="YES",
    )
    assert "Dialogue:" not in ass_txt


def test_dry_run_produces_distinct_plans_and_zerum_staging_never_touches_grade(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("FLOW_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("FLOW_OUTPUT_DIR", str(tmp_path / "outputs"))
    monkeypatch.setenv("FLOW_ZERUM_STAGING_DIR", str(tmp_path / "forja-prontos"))
    cfg = FlowStudioConfig.from_env()
    runner = BatchRunner(cfg)

    job = runner.run_pilots(RECIPES_DIR / "us_ed_ed56_149k.json", count=2, dry_run=True)
    assert job.status == "completed"
    assert job.completed_count == 2
    p1 = json.loads(Path(job.results[0].output_path).read_text(encoding="utf-8"))
    p2 = json.loads(Path(job.results[1].output_path).read_text(encoding="utf-8"))
    assert p1["recipe"]["scenes"][0]["image_prompt"] != p2["recipe"]["scenes"][0]["image_prompt"]

    # Test ZerumQueueAdapter disabled when blank
    assert ZerumQueueAdapter("").is_enabled() is False
    # Test stage_verified_video with dummy file
    dummy = tmp_path / "sample.mp4"
    dummy.write_bytes(b"\x00" * 16384)
    st = stage_verified_video(
        dummy,
        staging_dir=tmp_path / "forja-prontos",
        format_id="US_ED_ED56_149K",
        job_id="J1",
        video_index=1,
        ready_for_zerum_grade=True,
    )
    assert st["ok"] is True
    manifest = json.loads((tmp_path / "forja-prontos" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["total_videos"] == 1
    assert manifest["verified_ready_count"] == 1
    assert not (tmp_path / "forja-prontos" / "grade-2026-12-21.json").exists()


def test_zero_credit_guard_blocks_paid_and_allows_interpolation_lp(tmp_path: Path, monkeypatch) -> None:
    import pytest
    from flow_engine.client import FlowClient

    monkeypatch.setenv("FLOW_DATA_DIR", str(tmp_path / "data"))
    cfg = FlowStudioConfig.from_env()
    client = FlowClient(cfg)
    ep = client._get_ep("http://127.0.0.1:9225")
    ep.model_costs_cache = {
        "veo_3_1_i2v_lite_low_priority": {"1": None, "2": None, "3": 0},
        "veo_3_1_interpolation_lite_low_priority": {"1": None, "2": None, "3": 0},
        "veo_3_1_interpolation_lite": {"1": 10, "2": 10, "3": 5},
        "macaron_cookie_i2v_fl_8s": {"1": 24, "2": 24, "3": 24},
    }
    # 0-credit LP models pass cleanly
    client.assert_zero_credit_model("veo_3_1_i2v_lite_low_priority", "http://127.0.0.1:9225")
    client.assert_zero_credit_model("veo_3_1_interpolation_lite_low_priority", "http://127.0.0.1:9225")
    # Paid models MUST raise RuntimeError
    with pytest.raises(RuntimeError, match="PAID_MODEL_BLOCKED_ZERO_CREDIT_GUARD"):
        client.assert_zero_credit_model("veo_3_1_interpolation_lite", "http://127.0.0.1:9225")
    with pytest.raises(RuntimeError, match="PAID_MODEL_BLOCKED_ZERO_CREDIT_GUARD"):
        client.assert_zero_credit_model("macaron_cookie_i2v_fl_8s", "http://127.0.0.1:9225")


def test_zerum_staging_bitexact_strips_encoder_and_lavf(tmp_path: Path) -> None:
    import re
    import subprocess
    from adapters.zerum_queue import stage_verified_video
    from flow_engine.hw import find_ffmpeg, find_ffprobe

    src = tmp_path / "src_with_lavf.mp4"
    subprocess.run(
        [
            find_ffmpeg(), "-nostdin", "-y", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=gray:s=360x640:r=30:d=1.0",
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=1.0",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
            str(src),
        ],
        check=True,
    )
    st = stage_verified_video(
        src,
        staging_dir=tmp_path / "staging",
        format_id="BITEXACT_TEST",
        job_id="J_BE",
        video_index=1,
        ready_for_zerum_grade=True,
    )
    assert st["ok"] is True
    staged = Path(st["staged_path"])
    probe = json.loads(
        subprocess.check_output(
            [find_ffprobe(), "-v", "error", "-show_format", "-show_streams", "-of", "json", str(staged)],
            text=True,
        )
    )
    assert "encoder" not in (probe.get("format", {}).get("tags") or {})
    raw = staged.read_bytes()
    pos, non_mdat = 0, bytearray()
    while pos + 8 <= len(raw):
        sz = int.from_bytes(raw[pos : pos + 4], "big")
        bt = raw[pos + 4 : pos + 8]
        if sz == 1:
            sz = int.from_bytes(raw[pos + 8 : pos + 16], "big")
        elif sz == 0:
            sz = len(raw) - pos
        if sz < 8:
            break
        if bt != b"mdat":
            non_mdat.extend(raw[pos : pos + sz])
        pos += sz
    assert not re.findall(rb"(?i)(lavf|lavc|ffmpeg|encoder|\xa9too)", bytes(non_mdat))


def test_resolve_scene_trim_guards_interpolation_tail(tmp_path: Path, monkeypatch) -> None:
    from flow_engine.models import SceneSpec
    from flow_engine import runner as runner_mod

    monkeypatch.setattr(runner_mod, "get_media_duration", lambda _p: 5.0)
    sc = SceneSpec(
        index=2,
        image_prompt="start",
        end_image_prompt="end",
        use_end_frame=True,
        video_prompt="silent cliffhanger",
        speech="",
        min_duration_s=4.3,
        max_duration_s=5.0,
    )
    t_ini, t_dur, _ = runner_mod.BatchRunner._resolve_scene_trim(tmp_path / "dummy.mp4", sc)
    assert t_ini == 0.0
    assert t_dur <= 4.55  # At least 0.45s tail safety margin guarded on 5.0s interpolation clip
