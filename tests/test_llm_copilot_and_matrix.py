"""Tests for LLMCopilot, FlowClient.generate_text / generate_preview_image, and BatchRunner.run_matrix."""

from __future__ import annotations

import json
from pathlib import Path

from adapters.llm_copilot import LLMCopilot
from flow_engine import BatchRunner, FlowClient, FlowStudioConfig


def test_llm_copilot_offline_fallback_and_pinned_virals(tmp_path: Path) -> None:
    cfg = FlowStudioConfig(data_dir=tmp_path / "data", output_dir=tmp_path / "out", llm_provider="offline_heuristic")
    copilot = LLMCopilot(cfg)
    assert copilot.active_provider() == "offline_heuristic"

    res = copilot.brainstorm_chat(
        "Create 3 fresh hooks for a morning cinnamon & baking soda tea",
        pinned_virals=[{"viral_id": "US_WL::SOD08", "title": "Morning Glass", "sales": 7, "full_transcript": "Wait before coffee"}],
        board_cards={"hook": [], "mechanism": [], "visual": [], "cta": []},
        language="en",
    )
    assert res["ok"] is True
    assert res["provider"] == "offline_heuristic"
    assert len(res["suggested_cards"]) >= 3
    assert all(c["column"] in ("hook", "mechanism", "visual", "cta") for c in res["suggested_cards"])


def test_llm_copilot_uses_flow_cdp_when_available(tmp_path: Path, monkeypatch) -> None:
    cfg = FlowStudioConfig(data_dir=tmp_path / "data", output_dir=tmp_path / "out", llm_provider="auto")
    client = FlowClient(cfg)
    monkeypatch.setattr(client, "discover_endpoints", lambda force_scan=False: ["http://127.0.0.1:9232"])
    monkeypatch.setattr(
        client,
        "generate_text",
        lambda prompt, system_prompt="", model="gemini-3-flash-preview", cdp_url=None: {
            "ok": True,
            "text": json.dumps(
                {
                    "reply": "Based on your 7-sales winner, test this visual swap.",
                    "suggested_cards": [
                        {
                            "column": "hook",
                            "title": "Spoon Test Hook",
                            "text": "Do this spoon check before breakfast.",
                            "visual_prompt": "24mm pastel kitchen",
                            "action": "Holds spoon",
                            "source_viral_id": "US_WL::SOD08",
                        }
                    ],
                }
            ),
            "cdp_url": "http://127.0.0.1:9232",
        },
    )

    copilot = LLMCopilot(cfg, flow_client=client)
    assert copilot.active_provider() == "flow_cdp"
    res = copilot.brainstorm_chat("Suggest a hook", pinned_virals=[{"viral_id": "US_WL::SOD08"}])
    assert res["ok"] is True
    assert res["provider"] == "flow_cdp"
    assert res["suggested_cards"][0]["title"] == "Spoon Test Hook"


def test_batch_runner_run_matrix_dry_run_preserves_exact_copy(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("FLOW_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("FLOW_OUTPUT_DIR", str(tmp_path / "outputs"))
    cfg = FlowStudioConfig.from_env()
    runner = BatchRunner(cfg)

    recipes = [
        {
            "format_id": f"MAT_V{i}",
            "scenes": [
                {"index": 0, "image_prompt": "Pastel kitchen", "video_prompt": f"Exact hook {i}", "speech": f"Exact hook {i}"},
                {"index": 1, "image_prompt": "Countertop", "video_prompt": f"Exact mech {i}", "speech": f"Exact mech {i}"},
            ],
        }
        for i in range(1, 5)
    ]
    job = runner.run_matrix(recipes, count_per_variation=1, dry_run=True)
    assert job.mode == "matrix"
    assert job.status == "completed"
    assert job.requested_count == 4
    assert job.completed_count == 4
    assert job.video_model == "veo_3_1_i2v_lite_low_priority"

    plan = json.loads(Path(job.results[0].output_path).read_text(encoding="utf-8"))
    assert plan["recipe"]["preserve_exact_copy"] is True
    assert plan["recipe"]["scenes"][0]["speech"] == "Exact hook 1"


def test_flow_client_generate_preview_image_contract(tmp_path: Path, monkeypatch) -> None:
    cfg = FlowStudioConfig(data_dir=tmp_path / "data", output_dir=tmp_path / "out")
    client = FlowClient(cfg)

    monkeypatch.setattr(
        client,
        "generate_image",
        lambda prompt, refs=None, model=None, aspect=2, cdp_url=None: {
            "ok": True,
            "mediaId": "img-123",
            "cands": ["img-123"],
            "cdp_url": "http://127.0.0.1:9226",
        },
    )

    def _fake_poll(cands, kind="image", dest_path=None, timeout_s=180, poll_interval_s=2.5, cdp_url=None):
        Path(dest_path).write_bytes(b"fakejpg")
        return {"ok": True, "mediaId": "img-123", "arquivo": str(dest_path), "cdp_url": cdp_url}

    monkeypatch.setattr(client, "poll_media", _fake_poll)
    out_p = tmp_path / "preview.jpg"
    res = client.generate_preview_image("Pastel kitchen preview", output_path=out_p)
    assert res["ok"] is True
    assert out_p.is_file()
    assert res["mediaId"] == "img-123"
