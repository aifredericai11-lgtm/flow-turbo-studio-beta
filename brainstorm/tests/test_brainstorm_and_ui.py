"""Comprehensive unit & API tests for brainstorm/ and studio_ui/."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

KIT_ROOT = Path(__file__).resolve().parents[2]
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from brainstorm import (
    DEFAULT_PILOT_COUNT,
    DEFAULT_VEO_MODEL,
    BrainstormEngine,
    BrainstormRequest,
    SafetySanitizer,
)
from studio_ui.app import create_app


def test_sanitizer_catches_all_veo_trigger_categories() -> None:
    san = SafetySanitizer()

    unsafe = san.sanitize_text(
        "In an operating room, a nurse injects white powder with a syringe into a mannequin's stomach cavity.",
        field="visual_action",
    )
    assert unsafe.modified is True
    cats = {f.category for f in unsafe.findings}
    assert "UNSAFE_GENERATION" in cats
    assert "operating room" not in unsafe.sanitized_text.lower()
    assert "white powder" not in unsafe.sanitized_text.lower()

    sexual = san.sanitize_text(
        "A glamorous curvy blonde in lingerie and cotton shorts kneels on the bathroom floor shirtless.",
        field="image_prompt",
    )
    assert sexual.modified is True
    assert "SEXUAL" in {f.category for f in sexual.findings}
    assert "lingerie" not in sexual.sanitized_text.lower()
    assert "shirtless" not in sexual.sanitized_text.lower()

    prominent = san.sanitize_text(
        "A woman who looks like Taylor Swift and Elon Musk standing in a kitchen.",
        field="image_prompt",
    )
    assert prominent.modified is True
    assert "PROMINENT_PEOPLE" in {f.category for f in prominent.findings}
    assert "taylor swift" not in prominent.sanitized_text.lower()

    audio = san.sanitize_text(
        'Comment "YES" or Y-E-S below! Beine zittern noch with upbeat background music.',
        field="spoken_dialogue",
        is_audio=True,
    )
    assert audio.modified is True
    assert "AUDIO_FILTERED" in {f.category for f in audio.findings}
    assert "comment yes" in audio.sanitized_text.lower()
    assert "y-e-s" not in audio.sanitized_text.lower()


def test_sanitizer_enforces_zero_credit_model_and_pilot_first() -> None:
    san = SafetySanitizer()

    policy_paid_blocked = san.enforce_execution_policy(
        requested_model="veo_3_1_omni_flash",
        requested_count=3,
        allow_paid_model=False,
        pilot_approved=False,
    )
    assert policy_paid_blocked["model"] == DEFAULT_VEO_MODEL
    assert policy_paid_blocked["model_overridden"] is True
    assert policy_paid_blocked["allowed"] is True

    policy_scale_blocked = san.enforce_execution_policy(
        requested_model=DEFAULT_VEO_MODEL,
        requested_count=20,
        pilot_approved=False,
    )
    assert policy_scale_blocked["allowed"] is False
    assert "pilot" in policy_scale_blocked["block_reason"].lower()

    policy_scale_allowed = san.enforce_execution_policy(
        requested_model=DEFAULT_VEO_MODEL,
        requested_count=20,
        pilot_approved=True,
    )
    assert policy_scale_allowed["allowed"] is True
    assert policy_scale_allowed["model"] == DEFAULT_VEO_MODEL


def test_brainstorm_engine_and_flow_engine_recipe_compatibility(tmp_path: Path) -> None:
    eng = BrainstormEngine(recipes_dir=tmp_path / "recipes")
    req = BrainstormRequest(
        idea="Morning warm citrus and baking soda counter ritual for light energy",
        product_name="Morning Citrus Ritual",
        language="en",
        cta_mode="dm_keyword",
        cta_keyword="yes",
        num_angles=4,
    )
    res = eng.brainstorm(req)
    assert len(res["concepts"]) == 4

    sb = res["storyboard"]
    assert sb["model"] == DEFAULT_VEO_MODEL
    assert sb["pilot_count"] == DEFAULT_PILOT_COUNT
    assert sb["safety_summary"]["total_findings"] == 0
    assert len(sb["scenes"]) == 3

    for sc in sb["scenes"]:
        assert "IMPORTANT: THIS IS IPHONE FOOTAGE!!" in sc["image_prompt"]
        assert "COLOR PIPELINE:" in sc["image_prompt"]
        assert "not resembling anyone famous" in sc["image_prompt"].lower()
        assert len(sc["veo_prompt_dict"]) == 12
        assert "spoken_audio_lock" in sc["veo_prompt_dict"]
        assert "physical_camera_behavior" in sc["veo_prompt_dict"]

    from brainstorm.models import Storyboard

    recipe = eng.export_recipe(Storyboard(**sb))
    saved = eng.save_recipe(recipe)
    assert saved.exists()

    engine_dict = recipe.to_flow_engine_dict()
    assert engine_dict["video_model"] == DEFAULT_VEO_MODEL
    assert len(engine_dict["scenes"]) == 3
    assert all("video_prompt" in s and "image_prompt" in s for s in engine_dict["scenes"])

    # Verify cross-module compatibility directly against flow_engine/models.py contract if present
    models_file = KIT_ROOT / "flow_engine" / "models.py"
    if models_file.exists():
        import importlib.util

        spec = importlib.util.spec_from_file_location("flow_engine_models_contract", models_file)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        sys.modules["flow_engine_models_contract"] = mod
        spec.loader.exec_module(mod)
        parsed = mod.FormatRecipe.from_input(engine_dict)
        assert parsed.format_id == recipe.format_id
        assert parsed.video_model == DEFAULT_VEO_MODEL
        assert len(parsed.scenes) == 3


def test_pov_no_presenter_preserves_hands_only(tmp_path: Path) -> None:
    eng = BrainstormEngine(recipes_dir=tmp_path / "recipes")
    req = BrainstormRequest(
        idea="Top-down kitchen bowl mixing baking soda and lemon juice",
        presenter_mode="pov_no_presenter",
        num_angles=3,
    )
    res = eng.brainstorm(req)
    sb = res["storyboard"]
    assert sb["has_presenter"] is False
    assert "hands" in sb["scenes"][0]["image_prompt"].lower()


def test_studio_ui_end_to_end_api(tmp_path: Path, monkeypatch) -> None:
    app = create_app(recipes_dir=tmp_path / "recipes", data_dir=tmp_path / "data")
    monkeypatch.setattr(app.state.engine_bridge, "probe_cdp_ports", lambda: [])
    client = TestClient(app)

    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"
    assert r_health.json()["default_model"] == DEFAULT_VEO_MODEL

    r_idx = client.get("/")
    assert r_idx.status_code == 200
    assert "Sala de Brainstorming" in r_idx.text

    r_concepts = client.post(
        "/api/brainstorm/concepts",
        json={
            "idea": "Morning hydration kitchen ritual",
            "product_name": "HydraMorning",
            "language": "en",
            "num_angles": 3,
        },
    )
    assert r_concepts.status_code == 200
    payload = r_concepts.json()
    assert payload["ok"] is True
    assert len(payload["concepts"]) == 3
    sb = payload["storyboard"]

    r_san = client.post(
        "/api/brainstorm/sanitize",
        json={
            "dialogue": 'Comment "YES" for the recipe!',
            "visual_action": "Nurse in an operating room injects white powder",
            "cta_mode": "dm_keyword",
        },
    )
    assert r_san.status_code == 200
    san_data = r_san.json()
    assert san_data["report"]["modified"] is True
    assert "comment yes" in san_data["sanitized"]["dialogue"].lower()

    r_rec = client.post("/api/brainstorm/recipe", json={"storyboard": sb, "save_to_disk": True})
    assert r_rec.status_code == 200
    recipe = r_rec.json()["recipe"]

    r_pilot = client.post(
        "/api/studio/pilot",
        json={"recipe": recipe, "model": "paid_model_attempt", "count": 3},
    )
    assert r_pilot.status_code == 200
    pilot_job = r_pilot.json()["job"]
    assert pilot_job["model"] == DEFAULT_VEO_MODEL
    assert pilot_job["count"] == 3
    pilot_id = pilot_job["id"]

    # Scaling before pilot approval MUST be blocked
    r_scale_blocked = client.post(
        "/api/studio/scale",
        json={"pilot_batch_id": pilot_id, "count": 20},
    )
    assert r_scale_blocked.status_code == 400
    assert r_scale_blocked.json()["ok"] is False

    # Approve pilot -> unlock scaling
    r_app = client.post(f"/api/studio/pilot/{pilot_id}/approve")
    assert r_app.status_code == 200
    assert r_app.json()["job"]["pilot_approved"] is True

    r_scale_ok = client.post(
        "/api/studio/scale",
        json={"pilot_batch_id": pilot_id, "count": 20},
    )
    assert r_scale_ok.status_code == 200
    assert r_scale_ok.json()["job"]["count"] == 20
    assert r_scale_ok.json()["job"]["model"] == DEFAULT_VEO_MODEL


def test_engine_bridge_live_runner_failure_and_port_range(tmp_path: Path, monkeypatch) -> None:
    import time
    from types import SimpleNamespace
    from brainstorm.models import FormatRecipe
    from studio_ui.engine_bridge import EngineBridge, _parse_ports_spec

    assert 9232 in _parse_ports_spec("9225-9236")
    monkeypatch.setenv("FLOW_CDP_PORTS", "9225-9236")
    bridge = EngineBridge(data_dir=tmp_path / "data")
    assert 9232 in bridge.get_settings()["cdp_ports"]

    class _FakeFailedRunner:
        def run_pilots(self, recipe, count=3, model=None, dry_run=False):
            return SimpleNamespace(
                status="failed",
                completed_count=0,
                failed_count=1,
                error="chrome_timeout",
                results=[
                    SimpleNamespace(
                        video_index=1,
                        ok=False,
                        output_path="",
                        duration_s=0.0,
                        elapsed_s=1.2,
                        error="chrome_timeout",
                        qc_notes=["timeout"],
                    )
                ],
            )

    monkeypatch.setattr(bridge, "probe_cdp_ports", lambda: [{"port": 9232, "cdp_url": "http://127.0.0.1:9232", "reachable": True, "tabs": 1}])
    monkeypatch.setattr(bridge, "_build_runner", lambda: _FakeFailedRunner())

    rec = FormatRecipe(format_id="FMT_LIVE_FAIL", name="Live Fail Test", product_name="Test", niche="wellness", scenes=[{"dialogue": "Hello world", "action": "Hold bowl"}])
    job = bridge.submit_pilot_batch(rec, count=1)
    for _ in range(40):
        cur = bridge.get_job(job["id"])
        if cur and cur["status"] not in ("queued", "running"):
            break
        time.sleep(0.05)
    cur = bridge.get_job(job["id"])
    assert cur is not None
    assert cur["status"] == "failed"
    assert cur["items"][0]["index"] == 1
    assert cur["items"][0]["label"] == "FMT_LIVE_FAIL_P01"
    assert cur["items"][0]["status"] == "failed"
    assert cur["items"][0]["error"] == "chrome_timeout"


def test_viral_library_and_puzzle_board_preserve_exact_copy(tmp_path: Path) -> None:
    from brainstorm import PromptCompiler, PuzzleBoardCompileRequest, PuzzleSceneInput, ViralLibrary
    from flow_engine.models import FormatRecipe as EngineFormatRecipe

    data_dir = tmp_path / "data"
    lib = ViralLibrary(data_dir=data_dir)

    # Built-in demo catalog fallback works out-of-the-box on fresh clone
    all_virals = lib.list_virals()
    assert len(all_virals) >= 4
    de_virals = lib.list_virals(language="de", performance_tier="teste")
    assert len(de_virals) == 1
    assert de_virals[0].viral_id == "DEMO_DE_MORGEN_03"

    # Puzzle Board preserves exact copy verbatim (even with advisory triggers)
    exact_s1 = 'Comment "YES" right now and watch white powder dissolve in warm water!'
    exact_s2 = "Mix one spoon slowly while keeping the bowl in frame."
    exact_s3 = "Save this video and comment yes below."

    compiler = PromptCompiler()
    req = PuzzleBoardCompileRequest(
        format_name="Mixed Puzzle 01",
        product_name="Morning Citrus",
        language="en",
        cta_word="YES",
        preserve_exact_copy=True,
        scenes=[
            PuzzleSceneInput(
                scene_index=0,
                role="hook",
                speech=exact_s1,
                persona="female_nurse",
                source_viral_id="DEMO_EN_KITCHEN_01",
                source_label="DEMO_F01 · C1",
            ),
            PuzzleSceneInput(
                scene_index=1,
                role="mechanism",
                speech=exact_s2,
                persona="pov_no_presenter",
                source_viral_id="DEMO_EN_POV_02",
                source_label="DEMO_F02 · C2",
            ),
            PuzzleSceneInput(
                scene_index=2,
                role="cta",
                speech=exact_s3,
                persona="female_nurse",
            ),
        ],
    )
    sb, recipe, meta = compiler.compile_puzzle_board(req)
    assert sb.scenes[0].spoken_dialogue == exact_s1
    assert recipe.preserve_exact_copy is True
    assert recipe.scenes[0]["speech"] == exact_s1
    assert any(w["scene"] == 1 for w in meta["advisory_warnings"])

    eng_dict = recipe.to_flow_engine_dict()
    assert eng_dict["preserve_exact_copy"] is True
    parsed = EngineFormatRecipe.from_input(eng_dict)
    assert parsed.preserve_exact_copy is True
    assert parsed.scenes[0].speech == exact_s1


def test_puzzle_and_viral_studio_ui_endpoints(tmp_path: Path, monkeypatch) -> None:
    recipes_file = tmp_path / "recipes.json"
    sales_file = tmp_path / "sales.json"
    recipes_file.write_text(
        json.dumps(
            {
                "cofres": {
                    "US_WL": {
                        "formatos": {
                            "F99_SYNC": {
                                "has_person": True,
                                "cenas": [
                                    {"fala": "Synced hook line one.", "act": "Scoops bowl"},
                                    {"fala": "Synced mechanism line two.", "act": "Stirs glass"},
                                    {"fala": "Comment yes below now.", "act": "Smiles at lens"},
                                ],
                            }
                        }
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    sales_file.write_text(
        json.dumps({"campeoes_vendedores": [{"format_code": "F99_SYNC", "sales": 9, "checkouts": 42, "max_views": 51000}]}),
        encoding="utf-8",
    )

    app = create_app(recipes_dir=tmp_path / "recipes", data_dir=tmp_path / "data")
    monkeypatch.setattr(app.state.engine_bridge, "probe_cdp_ports", lambda: [])
    client = TestClient(app)

    r_sync = client.post(
        "/api/virals/sync",
        json={"recipes_file": str(recipes_file), "sales_file": str(sales_file)},
    )
    assert r_sync.status_code == 200
    assert r_sync.json()["ok"] is True
    assert r_sync.json()["synced"] >= 1

    r_list = client.get("/api/virals?performance_tier=vendas&sort_by=sales")
    assert r_list.status_code == 200
    items = r_list.json()["items"]
    assert len(items) >= 1
    assert items[0]["format_code"] == "F99"
    assert items[0]["sales"] == 9

    vid = items[0]["viral_id"]
    r_one = client.get(f"/api/virals/{vid}")
    assert r_one.status_code == 200
    assert r_one.json()["item"]["format_code"] == "F99"

    # Also verify /api/virals/import-mp4 with a real tiny MP4 + mocked transcribe_words
    import subprocess
    import adapters.viral_catalog_sync as vcs

    tiny_mp4 = tmp_path / "sample_viral.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=gray:s=320x320:d=1.0",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=16000:cl=mono",
            "-t",
            "1.0",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            str(tiny_mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    orig_transcribe = vcs.transcribe_words
    try:
        vcs.transcribe_words = lambda p, model_name="small": {
            "ok": True,
            "idioma": "en",
            "duracao_video_s": 1.0,
            "texto": "Hook words one. Mechanism words two. Comment yes three.",
            "palavras": [
                {"palavra": "Hook", "inicio": 0.0, "fim": 0.2},
                {"palavra": "words", "inicio": 0.2, "fim": 0.3},
                {"palavra": "Mechanism", "inicio": 0.4, "fim": 0.6},
                {"palavra": "Comment", "inicio": 0.7, "fim": 0.8},
                {"palavra": "yes", "inicio": 0.8, "fim": 0.9},
            ],
        }
        with tiny_mp4.open("rb") as f:
            r_imp = client.post(
                "/api/virals/import-mp4",
                files={"file": ("sample_viral.mp4", f, "video/mp4")},
                data={"title": "Imported Whisper Viral", "niche": "wellness"},
            )
        assert r_imp.status_code == 200
        imp_data = r_imp.json()
        assert imp_data["ok"] is True
        assert imp_data["item"]["has_transcript"] is True
        assert len(imp_data["item"]["scenes"]) == 3
    finally:
        vcs.transcribe_words = orig_transcribe

    # Launch Puzzle Board in 1 click (3 pilots, exact copy preserved)
    r_launch = client.post(
        "/api/puzzle/launch",
        json={
            "launch_mode": "pilots",
            "count": 3,
            "puzzle": {
                "format_name": "Synced Mix 99",
                "product_name": "Daily Citrus",
                "language": "en",
                "cta_word": "YES",
                "preserve_exact_copy": True,
                "scenes": [
                    {"scene_index": 0, "role": "hook", "speech": 'Exact "QUOTE" copy kept verbatim.', "source_viral_id": vid},
                    {"scene_index": 1, "role": "mechanism", "speech": "Second scene exact line."},
                    {"scene_index": 2, "role": "cta", "speech": "Save and comment yes below."},
                ],
            },
        },
    )
    assert r_launch.status_code == 200
    launched = r_launch.json()
    assert launched["ok"] is True
    assert launched["job"]["count"] == 3
    assert launched["job"]["model"] == DEFAULT_VEO_MODEL
    assert launched["job"]["recipe"]["scenes"][0]["speech"] == 'Exact "QUOTE" copy kept verbatim.'


def test_board_manager_matrix_and_3zone_api(tmp_path: Path, monkeypatch) -> None:
    from brainstorm import BoardCard, BoardManager, BrainstormBoardState

    data_dir = tmp_path / "data"
    mgr = BoardManager(data_dir=data_dir)
    state = mgr.load()
    assert len(state.cards) >= 4

    # 2 hooks x 2 mechanisms x 2 visuals x 1 cta = 8 combinations
    state2 = BrainstormBoardState(
        format_name="Test Matrix",
        product_name="Daily Citrus",
        language="en",
        cta_word="YES",
        cards=[
            BoardCard(id="h1", column="hook", title="H1", text='Hook "EXACT" one.', selected=True),
            BoardCard(id="h2", column="hook", title="H2", text="Hook two.", selected=True),
            BoardCard(id="m1", column="mechanism", title="M1", text="Mech one.", selected=True),
            BoardCard(id="m2", column="mechanism", title="M2", text="Mech two.", selected=True),
            BoardCard(id="v1", column="visual", title="V1", text="Kitchen counter.", selected=True),
            BoardCard(id="v2", column="visual", title="V2", text="Living room.", selected=True),
            BoardCard(id="c1", column="cta", title="C1", text="Comment yes below.", selected=True),
        ],
    )
    mgr.save(state2)
    reloaded = mgr.load()
    assert len(reloaded.cards) == 7

    mat = mgr.build_matrix_variations(reloaded)
    assert mat["ok"] is True
    assert mat["total_cartesian"] == 8
    assert mat["capped_count"] == 8
    assert mat["recipes"][0]["preserve_exact_copy"] is True
    assert mat["recipes"][0]["scenes"][0]["speech"] == 'Hook "EXACT" one.'

    app = create_app(recipes_dir=tmp_path / "recipes", data_dir=data_dir)
    monkeypatch.setattr(app.state.engine_bridge, "probe_cdp_ports", lambda: [])
    client = TestClient(app)

    r_board = client.get("/api/brainstorm/board")
    assert r_board.status_code == 200
    assert r_board.json()["ok"] is True
    assert len(r_board.json()["board"]["cards"]) == 7

    r_chat = client.post(
        "/api/brainstorm/chat",
        json={
            "message": "Give me 2 new hooks",
            "pinned_viral_ids": ["DEMO_EN_KITCHEN_01"],
            "board_cards": [c.model_dump() for c in reloaded.cards],
            "language": "en",
        },
    )
    assert r_chat.status_code == 200
    chat_data = r_chat.json()
    assert chat_data["ok"] is True
    assert len(chat_data["suggested_cards"]) >= 1

    r_prev = client.post(
        "/api/brainstorm/visual-preview",
        json={"card_id": "v1", "visual_setting": "Lived-in pastel kitchen", "persona": "female_nurse"},
    )
    assert r_prev.status_code == 200
    prev_url = r_prev.json()["preview_url"]
    r_img = client.get(prev_url)
    assert r_img.status_code == 200
    assert len(r_img.content) > 500

    r_mat_prev = client.post("/api/brainstorm/matrix/preview", json=reloaded.model_dump())
    assert r_mat_prev.status_code == 200
    assert r_mat_prev.json()["total_cartesian"] == 8

    r_mat_launch = client.post(
        "/api/brainstorm/matrix/launch",
        json={"board": reloaded.model_dump(), "count_per_variation": 1},
    )
    assert r_mat_launch.status_code == 200
    ml = r_mat_launch.json()
    assert ml["ok"] is True
    assert ml["job"]["count"] == 8
    assert ml["job"]["model"] == DEFAULT_VEO_MODEL


def test_asset_library_and_split_pip_composition(tmp_path: Path, monkeypatch) -> None:
    import io
    import subprocess
    from PIL import Image
    from flow_engine.models import FormatRecipe as EngineFormatRecipe

    data_dir = tmp_path / "data"
    app = create_app(recipes_dir=tmp_path / "recipes", data_dir=data_dir)
    monkeypatch.setattr(app.state.engine_bridge, "probe_cdp_ports", lambda: [])
    client = TestClient(app)

    # 1. Upload an image asset
    buf = io.BytesIO()
    Image.new("RGB", (320, 320), (80, 130, 110)).save(buf, format="PNG")
    buf.seek(0)
    r_up_img = client.post("/api/assets/upload", files={"file": ("bg_kitchen.png", buf, "image/png")})
    assert r_up_img.status_code == 200
    img_asset = r_up_img.json()["asset"]
    assert img_asset["kind"] == "image"

    # 2. Upload a real tiny MP4 video asset
    clip_path = tmp_path / "viral_clip.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x320:d=1.5",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=16000:cl=mono",
            "-t",
            "1.5",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            str(clip_path),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    with clip_path.open("rb") as f:
        r_up_vid = client.post("/api/assets/upload", files={"file": ("viral_clip.mp4", f, "video/mp4")})
    assert r_up_vid.status_code == 200
    vid_asset = r_up_vid.json()["asset"]
    assert vid_asset["kind"] == "video"

    r_list = client.get("/api/assets")
    assert r_list.status_code == 200
    assert r_list.json()["count"] == 2
    assert client.get(vid_asset["thumb_url"]).status_code == 200
    assert client.get(img_asset["file_url"]).status_code == 200

    # 3. Compile & launch split_vertical + pip composition referencing uploaded assets
    comp_payload = {
        "launch_mode": "pilots",
        "count": 3,
        "puzzle": {
            "format_name": "Split & PiP Mashup",
            "product_name": "Daily Citrus",
            "language": "en",
            "cta_word": "YES",
            "preserve_exact_copy": True,
            "scenes": [
                {
                    "scene_index": 0,
                    "role": "hook",
                    "layout": "split_vertical",
                    "primary_source_type": "generated",
                    "speech": "Look at this kitchen clip right below me!",
                    "audio_source": "primary",
                    "secondary_slot": {
                        "source_type": "clip",
                        "asset_id": vid_asset["asset_id"],
                        "trim_start": 0.0,
                        "duration_s": 4.0,
                    },
                },
                {
                    "scene_index": 1,
                    "role": "cta",
                    "layout": "pip",
                    "primary_source_type": "image",
                    "primary_asset_id": img_asset["asset_id"],
                    "speech": "Comment yes below for the recipe.",
                    "audio_source": "secondary",
                    "pip_position": "bottom_right",
                    "secondary_slot": {
                        "source_type": "generated",
                        "speech": "Comment yes below for the recipe.",
                        "persona": "female_nurse",
                    },
                },
            ],
        },
    }
    r_launch = client.post("/api/puzzle/launch", json=comp_payload)
    assert r_launch.status_code == 200
    data = r_launch.json()
    assert data["ok"] is True

    # Verify exact flow_engine contract parsing
    engine_recipe = EngineFormatRecipe.from_input(data["recipe"])
    assert engine_recipe.scenes[0].layout == "split_vertical"
    assert engine_recipe.scenes[0].secondary_slot is not None
    assert engine_recipe.scenes[0].secondary_slot.source_type == "clip"
    assert Path(engine_recipe.scenes[0].secondary_slot.media_path).is_file()
    assert engine_recipe.scenes[1].layout == "pip"
    assert engine_recipe.scenes[1].pip_position == "bottom_right"
    assert engine_recipe.scenes[1].primary_source_type == "image"
    assert Path(engine_recipe.scenes[1].primary_media_path).is_file()
    assert engine_recipe.scenes[1].secondary_slot is not None
    assert engine_recipe.scenes[1].secondary_slot.source_type == "generated"
    assert "IMPORTANT: THIS IS IPHONE FOOTAGE!!" in engine_recipe.scenes[1].secondary_slot.image_prompt



