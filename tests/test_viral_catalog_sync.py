"""Tests for ViralCatalogSyncAdapter, MP4 Whisper import, CLI sync-virals, and preserve_exact_copy."""

from __future__ import annotations

import json
from pathlib import Path

from adapters.viral_catalog_sync import import_mp4_to_viral, sync_catalog
from cli import main
from flow_engine import BatchRunner, FlowStudioConfig


def test_sync_catalog_consolidates_recipes_sales_ranking_and_spy(tmp_path: Path, monkeypatch) -> None:
    recipes_p = tmp_path / "recipes.json"
    sales_p = tmp_path / "sales.json"
    ranking_p = tmp_path / "ranking.json"
    spy_p = tmp_path / "spy.json"

    recipes_p.write_text(
        json.dumps(
            {
                "cofres": {
                    "US_WL": {
                        "formatos": [
                            {
                                "fmt_code": "SOD08_MORNING_GLASS",
                                "nickname": "Morning Glass Routine",
                                "hub_taxonomy": {"format": "SOD08"},
                                "has_person": True,
                                "two_people": False,
                                "cenas": [
                                    {"role": "avatar_c1", "fala": "Hook copy exact", "s1_p1": "Kitchen scene", "act": "Holds glass", "lens_equiv": "24mm"},
                                    {"role": "c2", "fala": "Mechanism copy exact", "s1_p1": "Stirs spoon", "act": "Stirs"},
                                    {"role": "cta_c3", "fala": "Comment yes below", "s1_p1": "Smiles", "act": "Nods"},
                                ],
                            }
                        ]
                    },
                    "DE_ED": {
                        "formatos": [
                            {
                                "fmt_code": "NAT01_COUPLE",
                                "nickname": "German Couple Hook",
                                "has_person": True,
                                "two_people": True,
                                "cenas": [{"role": "c1", "fala": "Morgens im Bad", "s1_p1": "Bathroom", "act": "Talks"}],
                            }
                        ]
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    sales_p.write_text(
        json.dumps(
            {
                "campeoes_vendedores": [
                    {
                        "format_code": "SOD08",
                        "status": "CAMPEAO_VENDEDOR",
                        "sales": 7,
                        "checkouts": 107,
                        "vsl_visits": 420,
                        "total_views": 31731,
                        "max_views": 7673,
                        "override_reason": "SALES_FIRST_OVERRIDE",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    ranking_p.write_text(
        json.dumps(
            {
                "formats_by_code": {
                    "SOD08": {"degrau": "CAMPEAO", "total_views": 48000, "max_views": 18000, "reason_pt": "Top winner"},
                    "NAT01_COUPLE": {"degrau": "SECO", "total_views": 120, "max_views": 80, "cortado": True, "reason_pt": "Low views"},
                }
            }
        ),
        encoding="utf-8",
    )
    spy_p.write_text(
        json.dumps(
            {
                "reels": {
                    "999888777": {
                        "reel_id": "999888777",
                        "owner_name": "Healthy Kitchen Page",
                        "first_views": 52000,
                        "nicho": "wellness",
                        "duration_s": 18.5,
                        "published_at": "2026-12-19T10:00:00Z",
                        "transcript": "Try this simple morning glass habit before breakfast.",
                    }
                },
                "saves": {},
            }
        ),
        encoding="utf-8",
    )

    cfg = FlowStudioConfig(data_dir=tmp_path / "data", output_dir=tmp_path / "out")
    res = sync_catalog(cfg, recipes_file=recipes_p, sales_file=sales_p, ranking_file=ranking_p, spy_db_file=spy_p)
    assert res["ok"] is True
    assert res["count"] == 3

    cat = json.loads(cfg.virals_catalog_path.read_text(encoding="utf-8"))
    items = {it["viral_id"]: it for it in cat["items"]}

    sod = items["US_WL::SOD08_MORNING_GLASS"]
    assert sod["sales"] == 7
    assert sod["checkouts"] == 107
    assert sod["performance_tier"] == "vendas"
    assert sod["language"] == "en"
    assert sod["has_transcript"] is True
    assert len(sod["scenes"]) == 3
    assert sod["scenes"][0]["role"] == "hook"
    assert sod["scenes"][0]["spoken_copy"] == "Hook copy exact"

    de_item = items["DE_ED::NAT01_COUPLE"]
    assert de_item["language"] == "de"
    assert de_item["performance_tier"] == "seco"
    assert de_item["two_people"] is True

    spy_item = items["SPY::999888777"]
    assert spy_item["performance_tier"] == "viralizando"
    assert spy_item["max_views"] == 52000
    assert spy_item["has_transcript"] is True

    # Verify CLI sync-virals runs cleanly into isolated tmp dir
    monkeypatch.setenv("FLOW_DATA_DIR", str(tmp_path / "cli_data"))
    assert main(["sync-virals", "--recipes", str(recipes_p), "--sales", str(sales_p)]) == 0
    assert (tmp_path / "cli_data" / "virals_catalog.json").is_file()


def test_import_mp4_to_viral_with_mocked_whisper(tmp_path: Path, monkeypatch) -> None:
    mp4 = tmp_path / "sample_viral.mp4"
    mp4.write_bytes(b"\x00" * 1024)

    monkeypatch.setattr(
        "adapters.viral_catalog_sync.transcribe_words",
        lambda _p, model_name="small": {
            "ok": True,
            "idioma": "en",
            "duracao_video_s": 16.0,
            "texto": "Stop scrolling right now. Every morning mix this spoon. Comment yes below.",
            "palavras": [
                {"palavra": w, "inicio": i * 0.5, "fim": (i + 1) * 0.5}
                for i, w in enumerate("Stop scrolling right now. Every morning mix this spoon. Comment yes below.".split())
            ],
        },
    )

    cfg = FlowStudioConfig(data_dir=tmp_path / "data", output_dir=tmp_path / "out")
    res = import_mp4_to_viral(mp4, config=cfg, title="Sample Viral", niche="wl", target_scenes=3)
    assert res["ok"] is True
    item = res["item"]
    assert item["language"] == "en"
    assert item["has_transcript"] is True
    assert len(item["scenes"]) == 3
    assert item["scenes"][0]["role"] == "hook"
    assert item["scenes"][-1]["role"] == "cta"
    assert cfg.virals_catalog_path.is_file()


def test_runner_preserves_exact_copy_when_flagged(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("FLOW_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("FLOW_OUTPUT_DIR", str(tmp_path / "outputs"))
    cfg = FlowStudioConfig.from_env()
    runner = BatchRunner(cfg)

    exact_speech = "Do not touch my exact bloated belly or bedroom phrasing in tier 0."
    recipe = {
        "format_id": "EXACT_COPY_TEST",
        "preserve_exact_copy": True,
        "scenes": [
            {
                "index": 0,
                "image_prompt": "Pastel kitchen smartphone photo.",
                "video_prompt": exact_speech,
                "speech": exact_speech,
            }
        ],
    }
    job = runner.run_pilots(recipe, count=1, dry_run=True)
    assert job.status == "completed"
    plan = json.loads(Path(job.results[0].output_path).read_text(encoding="utf-8"))
    assert plan["recipe"]["scenes"][0]["speech"] == exact_speech
