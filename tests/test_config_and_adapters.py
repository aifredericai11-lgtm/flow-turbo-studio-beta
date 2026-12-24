"""Tests for FlowStudioConfig, zero-hardcoded-path portability, and non-blocking adapters."""

from __future__ import annotations

import json
import time
from pathlib import Path

from adapters.base import AdapterRegistry, BaseAdapter
from adapters.hub_001 import Hub001Adapter
from adapters.webhook import HttpWebhookAdapter
from flow_engine.config import FlowStudioConfig


class _SlowFailingAdapter(BaseAdapter):
    name = "slow_fail"

    def is_enabled(self) -> bool:
        return True

    def on_event(self, event_type: str, payload: dict) -> dict:
        raise RuntimeError("simulated network error")


def test_config_from_env_has_no_legacy_paths(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("FLOW_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("FLOW_OUTPUT_DIR", str(tmp_path / "outputs"))
    monkeypatch.setenv("FLOW_RECIPES_DIR", str(tmp_path / "recipes"))
    monkeypatch.setenv("FLOW_CDP_PORTS", "9225,9226")
    cfg = FlowStudioConfig.from_env()
    cfg.ensure_dirs()

    assert cfg.data_dir == (tmp_path / "data").resolve()
    assert cfg.output_dir == (tmp_path / "outputs").resolve()
    assert cfg.cdp_ports == [9225, 9226]
    assert cfg.default_video_model == "veo_3_1_i2v_lite_low_priority"
    assert "Hub001" not in str(cfg.data_dir)
    assert "Hub001" not in str(cfg.telemetry_path)
    assert not cfg.webhook_url
    assert not cfg.hub_enabled


def test_adapters_disabled_by_default() -> None:
    cfg = FlowStudioConfig()
    reg = AdapterRegistry.from_config(cfg)
    assert reg.active_adapters == []
    assert reg.emit("job_completed", {"job_id": "x"}) is False


def test_adapter_circuit_breaker_and_nonblocking_emit() -> None:
    reg = AdapterRegistry(adapters=[_SlowFailingAdapter()])
    t0 = time.monotonic()
    queued = reg.emit("job_completed", {"job_id": "1"})
    elapsed = time.monotonic() - t0
    assert queued is True
    assert elapsed < 0.2

    # Circuit opens after 3 synchronous failures
    for _ in range(3):
        res = reg.emit_sync("test", {})
        assert res[0]["ok"] is False
    res4 = reg.emit_sync("test", {})
    assert res4[0].get("skipped") == "circuit_open"
    reg.close()


def test_webhook_and_hub_adapters_disabled_when_blank() -> None:
    wh = HttpWebhookAdapter(url="", timeout_s=1.0)
    hub = Hub001Adapter(hub_url="", enabled=False)
    assert wh.is_enabled() is False
    assert hub.is_enabled() is False
    assert wh.on_event("job_completed", {})["skipped"] == "disabled"
    assert hub.on_event("job_completed", {})["skipped"] == "disabled"


def test_power_modes_and_cli_power(tmp_path: Path) -> None:
    from cli import main as cli_main
    from flow_engine.config import POWER_MODES, FlowStudioConfig, normalize_power_mode

    assert normalize_power_mode("1") == "normal"
    assert normalize_power_mode("2") == "turbo"
    assert normalize_power_mode("3") == "max"
    assert set(POWER_MODES.keys()) == {"normal", "turbo", "max"}

    cfg = FlowStudioConfig(project_root=tmp_path)
    cfg.apply_power_mode("turbo")
    assert cfg.power_mode == "turbo"
    assert cfg.video_chunk_max == 12
    assert cfg.max_workers == 14

    env_p = tmp_path / ".env"
    rc = cli_main(["power", "--mode", "max", "--env-file", str(env_p)])
    assert rc == 0
    txt = env_p.read_text(encoding="utf-8")
    assert "FLOW_POWER_MODE=max" in txt
    assert "FLOW_VIDEO_CHUNK_MAX=23" in txt
