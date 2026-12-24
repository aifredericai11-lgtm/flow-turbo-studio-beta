#!/usr/bin/env python3
"""
Flow Studio Kit CLI (`cli.py`).

Plug-and-play entrypoint for local automation, external pipelines, or HTTP server startup.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from adapters.viral_catalog_sync import import_mp4_to_viral, sync_catalog
from flow_engine.client import FlowClient
from flow_engine.config import POWER_MODES, FlowStudioConfig, normalize_power_mode
from flow_engine.hw import hardware_summary, launch_persistent_chrome
from flow_engine.runner import BatchRunner
from flow_engine.safety import sanitize_prompt


def _cmd_doctor(cfg: FlowStudioConfig) -> int:
    hw = hardware_summary()
    client = FlowClient(cfg)
    eps = client.discover_endpoints(force_scan=True)
    report = {
        "ok": True,
        "hardware": hw,
        "config": cfg.to_public_dict(),
        "discovered_cdp_endpoints": eps,
        "extension_present": (cfg.extension_dir / "flow-core.js").is_file(),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def _cmd_chrome(cfg: FlowStudioConfig, port: int, slot: int) -> int:
    ok = launch_persistent_chrome(cfg, port=port, slot=slot)
    print(json.dumps({"ok": ok, "cdp_url": f"http://127.0.0.1:{port}", "slot": slot}))
    return 0 if ok else 1


def _cmd_status(cfg: FlowStudioConfig) -> int:
    client = FlowClient(cfg)
    print(json.dumps(client.health(), ensure_ascii=False, indent=2))
    return 0


def _cmd_run(
    cfg: FlowStudioConfig,
    recipe_path: str,
    pilots: int | None,
    count: int | None,
    model: str | None,
    dry_run: bool,
) -> int:
    runner = BatchRunner(cfg)
    if count is not None:
        job = runner.run_batch(Path(recipe_path), count=count, model=model, dry_run=dry_run)
    else:
        job = runner.run_pilots(Path(recipe_path), count=pilots or 3, model=model, dry_run=dry_run)
    print(json.dumps(job.model_dump(), ensure_ascii=False, indent=2))
    return 0 if job.status == "completed" else 1


def _cmd_sanitize(prompt: str, retry_tier: int) -> int:
    cleaned, changes = sanitize_prompt(prompt, retry_tier=retry_tier)
    print(json.dumps({"prompt": cleaned, "changes": changes}, ensure_ascii=False, indent=2))
    return 0


def _cmd_server(cfg: FlowStudioConfig, host: str | None, port: int | None) -> int:
    import uvicorn
    from flow_engine.server import create_app

    app = create_app(cfg)
    uvicorn.run(app, host=host or cfg.studio_host, port=port or cfg.studio_port)
    return 0


def _cmd_sync_virals(
    cfg: FlowStudioConfig,
    recipes: str | None,
    sales: str | None,
    ranking: str | None,
    spy: str | None,
) -> int:
    res = sync_catalog(
        cfg,
        recipes_file=recipes,
        sales_file=sales,
        ranking_file=ranking,
        spy_db_file=spy,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


def _cmd_import_viral(
    cfg: FlowStudioConfig,
    mp4: str,
    title: str | None,
    language: str,
    niche: str,
    format_code: str | None,
    scenes: int,
) -> int:
    res = import_mp4_to_viral(
        mp4,
        config=cfg,
        title=title,
        language=language,
        niche=niche,
        format_code=format_code,
        target_scenes=scenes,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


def _update_env_power(env_path: Path, mode: str, preset: dict) -> None:
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.is_file() else []
    updates = {
        "FLOW_POWER_MODE": mode,
        "FLOW_VIDEO_CHUNK_MAX": str(preset["video_chunk_max"]),
        "FLOW_MAX_WORKERS": str(preset["max_workers"]),
        "FLOW_UPLOAD_COOLDOWN_S": str(int(preset["upload_cooldown_s"])),
    }
    seen: set[str] = set()
    new_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if "=" in stripped and not stripped.startswith("#"):
            k = stripped.split("=", 1)[0].strip()
            if k in updates:
                new_lines.append(f"{k}={updates[k]}")
                seen.add(k)
                continue
        new_lines.append(line)
    for k, v in updates.items():
        if k not in seen:
            new_lines.append(f"{k}={v}")
    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


def _cmd_power(cfg: FlowStudioConfig, mode: str | None, env_file: str | None) -> int:
    chosen = mode
    if not chosen:
        print("\nEscolha a potencia do motor:")
        print("  1) Modo Normal          (Seguro / PACK-4, zero Atividade Incomum)")
        print("  2) Modo Mais Geracoes   (Equilibrado / 12x, ~100-120 videos/h)")
        print("  3) Modo Potencia Maxima (Conta e Risco / 23x Super-Batch)")
        chosen = input("Opcao [1/2/3, padrao=1]: ").strip() or "1"

    key = normalize_power_mode(chosen)
    preset = cfg.apply_power_mode(key)
    target_env = Path(env_file) if env_file else (cfg.project_root / ".env")
    _update_env_power(target_env, key, preset)
    print(json.dumps({"ok": True, "power_mode": key, **preset, "env_file": str(target_env)}, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="flow-studio", description="Flow Studio Kit CLI")
    parser.add_argument("--env", default=None, help="Path to .env file")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="Check hardware, FFmpeg, extension, and Chrome CDP endpoints")

    p_chr = sub.add_parser("chrome", help="Launch persistent Chrome with Flow RPC extension")
    p_chr.add_argument("--port", type=int, default=9225)
    p_chr.add_argument("--slot", type=int, default=1)

    sub.add_parser("status", help="Inspect active Google Flow accounts and capabilities")

    p_run = sub.add_parser("run", help="Run pilot (3 videos) or batch job from a recipe JSON")
    p_run.add_argument("--recipe", required=True, help="Path to FormatRecipe JSON file")
    p_run.add_argument("--pilots", type=int, default=None, help="Run pilot batch (default 3)")
    p_run.add_argument("--count", type=int, default=None, help="Run full batch of N videos")
    p_run.add_argument("--model", default=None, help="Override video model")
    p_run.add_argument("--power", default=None, choices=["normal", "turbo", "max"], help="Power preset (normal, turbo, max)")
    p_run.add_argument("--dry-run", action="store_true", help="Validate & plan without calling Flow")

    p_san = sub.add_parser("sanitize", help="Run pre-flight Veo safety sanitizer on a prompt")
    p_san.add_argument("--prompt", required=True)
    p_san.add_argument("--tier", type=int, default=0)

    p_srv = sub.add_parser("server", help="Start HTTP REST API & Studio UI server")
    p_srv.add_argument("--host", default=None)
    p_srv.add_argument("--port", type=int, default=None)
    p_srv.add_argument("--power", default=None, choices=["normal", "turbo", "max"], help="Power preset (normal, turbo, max)")

    p_pwr = sub.add_parser("power", help="Select or change engine power mode (normal / turbo / max)")
    p_pwr.add_argument("--mode", default=None, help="Power mode: normal (1), turbo (2), or max (3)")
    p_pwr.add_argument("--env-file", default=None, help="Optional .env file to update")

    p_sync = sub.add_parser("sync-virals", help="Sync optional external recipes/sales/ranking/spy JSONs into virals_catalog.json")
    p_sync.add_argument("--recipes", default=None)
    p_sync.add_argument("--sales", default=None)
    p_sync.add_argument("--ranking", default=None)
    p_sync.add_argument("--spy", default=None)

    p_imp = sub.add_parser("import-viral", help="Transcribe a standalone MP4 with Whisper into virals_catalog.json")
    p_imp.add_argument("--mp4", required=True)
    p_imp.add_argument("--title", default=None)
    p_imp.add_argument("--language", default="auto")
    p_imp.add_argument("--niche", default="general")
    p_imp.add_argument("--format-code", default=None)
    p_imp.add_argument("--scenes", type=int, default=3)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cfg = FlowStudioConfig.from_env(env_file=args.env)
    cfg.ensure_dirs()

    if args.command == "doctor":
        return _cmd_doctor(cfg)
    if args.command == "chrome":
        return _cmd_chrome(cfg, port=args.port, slot=args.slot)
    if args.command == "status":
        return _cmd_status(cfg)
    if args.command == "power":
        return _cmd_power(cfg, mode=args.mode, env_file=args.env_file or args.env)
    if args.command == "run":
        if args.power:
            cfg.apply_power_mode(args.power)
        return _cmd_run(cfg, args.recipe, args.pilots, args.count, args.model, args.dry_run)
    if args.command == "sanitize":
        return _cmd_sanitize(args.prompt, args.tier)
    if args.command == "server":
        if args.power:
            cfg.apply_power_mode(args.power)
        return _cmd_server(cfg, args.host, args.port)
    if args.command == "sync-virals":
        return _cmd_sync_virals(cfg, args.recipes, args.sales, args.ranking, args.spy)
    if args.command == "import-viral":
        return _cmd_import_viral(cfg, args.mp4, args.title, args.language, args.niche, args.format_code, args.scenes)
    return 1


if __name__ == "__main__":
    sys.exit(main())
