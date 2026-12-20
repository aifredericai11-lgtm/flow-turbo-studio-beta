"""Contract tests for FlowClient, BatchRunner, VideoAssembler, VisualJudge, Safety & FastAPI server."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from flow_engine import (
    BatchRunner,
    FlowClient,
    FlowStudioConfig,
    FormatRecipe,
    VideoAssembler,
    VisualJudge,
    sanitize_prompt,
)
from flow_engine.server import create_app


def _sample_recipe() -> dict:
    return {
        "format_id": "TEST_UGC_01",
        "title": "Morning Kitchen Demo",
        "language": "en",
        "cta_word": "YES",
        "subtitle_style": "apenas_cta",
        "scenes": [
            {
                "index": 0,
                "image_prompt": "Raw 24mm smartphone photo in a pastel kitchen, nurse holding a bowl.",
                "video_prompt": "She speaks naturally to the camera.",
                "speech": "Have you noticed what happens when you try this simple morning habit?",
            },
            {
                "index": 1,
                "image_prompt": "Same nurse stirring the mixture on the countertop.",
                "video_prompt": "She stirs the bowl calmly while explaining.",
                "speech": "Every person I share this with keeps asking for the exact proportions.",
            },
            {
                "index": 2,
                "image_prompt": "Same nurse smiling toward the lens.",
                "video_prompt": "She gestures naturally toward the comment section.",
                "speech": "Comment yes below and I will send you the full recipe.",
                "is_cta": True,
            },
        ],
    }


def test_safety_sanitizer_rewrites_veo_triggers() -> None:
    dirty = "A glamorous curvy wife in off-both-shoulders V-neck satin shirt kneels on the bathroom floor holding a geoduck clam that stretches and rises tall and straight upward in front of her chest."
    cleaned, changes = sanitize_prompt(dirty, retry_tier=0)
    assert changes
    assert "geoduck" not in cleaned.lower()
    assert "kneels on the bathroom floor" not in cleaned.lower()
    assert "glamorous curvy" not in cleaned.lower()


def test_capability_routing_excludes_non_ultra_from_lp_video(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("FLOW_DATA_DIR", str(tmp_path / "data"))
    cfg = FlowStudioConfig.from_env()
    client = FlowClient(cfg)
    client._pool_lock  # sanity check attribute
    client._active_pool_cache = (9e12, ["http://127.0.0.1:9225", "http://127.0.0.1:9226"])
    ep_img = client._get_ep("http://127.0.0.1:9225")
    ep_img.supports_video_lp = False  # family / non-Ultra account
    ep_vid = client._get_ep("http://127.0.0.1:9226")
    ep_vid.supports_video_lp = True   # Ultra account

    chosen_video = client.choose_endpoint(for_video_lp=True)
    assert chosen_video == "http://127.0.0.1:9226"


def test_flow_client_auto_upgrades_legacy_core_version() -> None:
    import inspect
    src = inspect.getsource(FlowClient._eval_js)
    assert "0.5.4-clean" in src
    assert "maxVideoBatch !== 23" in src


def test_batch_runner_pilots_dry_run(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("FLOW_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("FLOW_OUTPUT_DIR", str(tmp_path / "outputs"))
    cfg = FlowStudioConfig.from_env()
    runner = BatchRunner(cfg)

    job = runner.run_pilots(_sample_recipe(), count=3, dry_run=True)
    assert job.status == "completed"
    assert job.completed_count == 3
    assert job.video_model == "veo_3_1_i2v_lite_low_priority"
    assert len(runner.list_jobs()) == 1
    assert runner.get_status(job.job_id)["ok"] is True


def test_assembler_generates_ass_and_visual_judge_checks_frame(tmp_path: Path) -> None:
    cfg = FlowStudioConfig(data_dir=tmp_path / "data", output_dir=tmp_path / "out")
    assembler = VideoAssembler(cfg)
    ass_txt = assembler.generate_ass_subtitles(
        [
            {"duracao": 5.0, "fala": "Look at this."},
            {"duracao": 5.0, "fala": "Comment yes below."},
        ],
        style="apenas_cta",
        cta_word="YES",
    )
    assert "[V4+ Styles]" in ass_txt
    assert "COMMENT YES" in ass_txt

    judge = VisualJudge(cfg, lazy_models=True)
    blank = np.full((640, 360, 3), 210, dtype=np.uint8)
    analysis = judge.analyze_bgr(blank, load_biometrics=False)
    assert analysis["dark_ui_bar"] is False
    assert analysis["n_faces"] == 0


def test_fastapi_server_endpoints_dry_run(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("FLOW_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("FLOW_OUTPUT_DIR", str(tmp_path / "outputs"))
    cfg = FlowStudioConfig.from_env()
    app = create_app(cfg)
    tc = TestClient(app)

    r_health = tc.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["ok"] is True

    r_pilots = tc.post("/api/v1/jobs/pilots", json={"recipe": _sample_recipe(), "count": 3, "dry_run": True})
    assert r_pilots.status_code == 200
    body = r_pilots.json()
    assert body["ok"] is True
    assert body["job"]["completed_count"] == 3
    assert body["job"]["video_model"] == "veo_3_1_i2v_lite_low_priority"

    # Also verify Studio UI + Brainstorm router mounted cleanly
    r_ui = tc.get("/")
    assert r_ui.status_code == 200
    r_concepts = tc.post(
        "/api/brainstorm/concepts",
        json={"idea": "Morning lemon baking soda kitchen demo", "product_name": "FreshRoutine", "language": "en"},
    )
    assert r_concepts.status_code == 200
    assert r_concepts.json()["ok"] is True


def test_polish_mp4_metadata_preserves_faststart_playback(tmp_path: Path) -> None:
    import shutil
    import subprocess
    import cv2
    from flow_engine.hw import find_ffmpeg, find_ffprobe

    ffmpeg_bin = find_ffmpeg()
    ffprobe_bin = find_ffprobe()
    if not (shutil.which(ffmpeg_bin) or Path(ffmpeg_bin).is_file()):
        return

    mp4 = tmp_path / "faststart_sample.mp4"
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=360x640:rate=30:duration=1.2",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1.2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(mp4),
        ],
        check=True,
    )

    cfg = FlowStudioConfig(data_dir=tmp_path / "data", output_dir=tmp_path / "out")
    assembler = VideoAssembler(cfg)
    assembler.polish_mp4_metadata(mp4, seed_idx=7)

    # Verify with ffprobe (decode packet check without NAL/AAC errors) and OpenCV
    proc = subprocess.run(
        [ffprobe_bin, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(mp4)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stderr.strip() == "", f"ffprobe reported errors: {proc.stderr}"
    assert float(proc.stdout.strip()) >= 1.0

    # Also decode full stream with ffmpeg -v error -f null - to catch any corrupt NAL/AAC offsets
    dec = subprocess.run(
        [ffmpeg_bin, "-v", "error", "-i", str(mp4), "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert dec.returncode == 0, dec.stderr
    assert dec.stderr.strip() == "", f"ffmpeg decode errors after udta injection: {dec.stderr}"

    cap = cv2.VideoCapture(str(mp4))
    assert cap.isOpened()
    n_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    ok, frame = cap.read()
    cap.release()
    assert n_frames >= 30
    assert ok and frame is not None and frame.shape == (640, 360, 3)


def test_visual_judge_persistence_and_secondary_face_filtering(tmp_path: Path, monkeypatch) -> None:
    import shutil
    import subprocess
    from flow_engine.hw import find_ffmpeg

    cfg = FlowStudioConfig(data_dir=tmp_path / "data", output_dir=tmp_path / "out")
    judge = VisualJudge(cfg, lazy_models=True)

    # 1) Secondary face filtering in analyze_bgr: low-confidence (<0.62) or tiny (<0.20*best) ignored
    class _FakeYunet:
        def setInputSize(self, _sz):
            pass

        def detect(self, _bgr):
            # [x, y, w, h, ..., score]
            return 1, np.array(
                [
                    [80, 100, 100, 120, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.92],   # primary (area=12000)
                    [220, 200, 80, 90, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.55],    # low-conf artifact (<0.62)
                    [10, 10, 20, 20, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.78],      # tiny reflection (400 < 2400)
                ],
                dtype=np.float32,
            )

    class _FakeSface:
        def alignCrop(self, bgr, _box):
            return bgr

        def feature(self, _aligned):
            return np.ones((1, 128), dtype=np.float32)

    judge._models_ready = True
    judge._yunet = _FakeYunet()
    judge._sface = _FakeSface()
    an_filtered = judge.analyze_bgr(np.full((640, 360, 3), 180, dtype=np.uint8), load_biometrics=False)
    assert an_filtered["n_faces"] == 1

    # 2) Persistence in audit_clip_visual: 1 spurious frame is tolerated, >= 2 frames reject
    ffmpeg_bin = find_ffmpeg()
    if not (shutil.which(ffmpeg_bin) or Path(ffmpeg_bin).is_file()):
        return
    mp4 = tmp_path / "neutral.mp4"
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=gray:s=360x640:rate=15:duration=1.2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(mp4),
        ],
        check=True,
    )

    def _run_with_sequence(seq: list[tuple[int, int]]):
        idx_box = {"i": 0}

        def _fake_analyze(_bgr, load_biometrics=True):
            i = min(idx_box["i"], len(seq) - 1)
            idx_box["i"] += 1
            nf, nh = seq[i]
            return {
                "n_faces": nf,
                "face_emb": None,
                "n_hands": nh,
                "dark_ui_bar": False,
                "dark_ui_reason": "",
                "small_gray": np.full((160, 90), 128, dtype=np.uint8),
                "dhash": 0,
            }

        monkeypatch.setattr(judge, "analyze_bgr", _fake_analyze)
        return judge.audit_clip_visual(mp4, expected_max_faces=1, max_allowed_hands=2, load_biometrics=False)

    # Single spurious face/hand hit at frame 0 -> tolerated
    ok1, why1, _ = _run_with_sequence([(2, 3), (1, 1), (1, 1), (1, 1), (1, 1), (1, 1)])
    assert ok1 is True, why1

    # Persistent extra face across 2 frames -> rejected
    ok2, why2, _ = _run_with_sequence([(2, 1), (1, 1), (2, 1), (1, 1), (1, 1), (1, 1)])
    assert ok2 is False
    assert "EXTRA_FACE_DETECTED" in why2

    # Persistent extra hand across 2 frames -> rejected
    ok3, why3, _ = _run_with_sequence([(1, 3), (1, 1), (1, 3), (1, 1), (1, 1), (1, 1)])
    assert ok3 is False
    assert "EXTRA_HAND_OR_ARM" in why3
