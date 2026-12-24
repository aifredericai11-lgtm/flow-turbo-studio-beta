"""Pytest environment isolation so tests never touch production ZERUM staging dirs."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _isolate_production_adapters(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FLOW_ZERUM_STAGING_DIR", "")
    monkeypatch.setenv("FLOW_HUB_ENABLED", "0")
    monkeypatch.setenv("FLOW_WEBHOOK_URL", "")
