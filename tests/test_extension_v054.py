"""Tests for extensao_flow_rpc (v0.5.4-clean, zero trap-main.js)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

EXT_DIR = Path(__file__).resolve().parent.parent / "extensao_flow_rpc"


def test_extension_manifest_has_no_trap_main() -> None:
    manifest_path = EXT_DIR / "manifest.json"
    assert manifest_path.is_file()
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    scripts = [js for cs in data.get("content_scripts", []) for js in cs.get("js", [])]
    assert scripts == ["flow-core.js"]
    assert not (EXT_DIR / "trap-main.js").exists()
    assert "trap-main" not in manifest_path.read_text(encoding="utf-8").lower()


def test_flow_core_v054_clean_contract() -> None:
    core_path = EXT_DIR / "flow-core.js"
    src = core_path.read_text(encoding="utf-8")
    assert "v: '0.5.4-clean'" in src
    assert "maxVideoBatch: 23" in src
    assert "eb1hJfTimeout: 120000" in src
    assert "window.grecaptcha.enterprise.execute" in src
    assert "trap-main" not in src.lower()
    assert "__zerumCandidateTrapV1" not in src

    node_bin = shutil.which("node")
    if node_bin:
        proc = subprocess.run([node_bin, "--check", str(core_path)], capture_output=True, text=True, check=False)
        assert proc.returncode == 0, proc.stderr
