"""
Clean bridge connecting studio_ui/ to flow_engine/ and adapters/ (when installed)
matching the exact contract defined by arquiteto-core, with safe non-blocking
fallbacks for standalone/dry-run usage.
"""

from __future__ import annotations

import json
import os
import socket
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from brainstorm.models import DEFAULT_PILOT_COUNT, DEFAULT_VEO_MODEL, FormatRecipe
from brainstorm.sanitizer import SafetySanitizer


def _default_data_dir() -> Path:
    env_dir = os.environ.get("FLOW_STUDIO_DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return Path.cwd() / ".flow_studio_data"


def _parse_ports_spec(raw: Any, default_range: tuple[int, int] = (9225, 9236)) -> list[int]:
    if isinstance(raw, list):
        parsed = [int(x) for x in raw if str(x).strip().isdigit()]
        return list(dict.fromkeys(parsed)) or list(range(default_range[0], default_range[1] + 1))
    text = str(raw or "").strip()
    if not text:
        return list(range(default_range[0], default_range[1] + 1))
    ports: list[int] = []
    for part in text.split(","):
        p_str = part.strip()
        if not p_str:
            continue
        if "-" in p_str:
            a_s, b_s = p_str.split("-", 1)
            if a_s.strip().isdigit() and b_s.strip().isdigit():
                a, b = int(a_s.strip()), int(b_s.strip())
                ports.extend(range(min(a, b), max(a, b) + 1))
        elif p_str.isdigit():
            ports.append(int(p_str))
    return list(dict.fromkeys(ports)) or list(range(default_range[0], default_range[1] + 1))


class EngineBridge:
    """
    Wraps `flow_engine` (`FlowStudioConfig`, `FlowClient`, `BatchRunner`, `VideoAssembler`, `VisualJudge`)
    and `adapters.AdapterRegistry` cleanly, with local state persistence & dry-run fallback.
    """

    def __init__(self, data_dir: Path | None = None, sanitizer: SafetySanitizer | None = None) -> None:
        self._flow_engine_modules = self._try_import_flow_engine()
        self.config_obj = self._build_config_obj()
        resolved_dir = data_dir or getattr(self.config_obj, "data_dir", None) or _default_data_dir()
        self.data_dir = Path(resolved_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.jobs_file = self.data_dir / "studio_jobs.json"
        self.settings_file = self.data_dir / "studio_settings.json"
        self.sanitizer = sanitizer or SafetySanitizer()
        self._lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._settings: dict[str, Any] = self._load_settings()
        self._load_jobs()

    def _try_import_flow_engine(self) -> dict[str, Any]:
        mods: dict[str, Any] = {"available": False}
        try:
            from flow_engine.config import FlowStudioConfig  # type: ignore
            from flow_engine.client import FlowClient  # type: ignore
            from flow_engine.runner import BatchRunner  # type: ignore

            mods["FlowStudioConfig"] = FlowStudioConfig
            mods["FlowClient"] = FlowClient
            mods["BatchRunner"] = BatchRunner
            try:
                from flow_engine.assembler import VideoAssembler  # type: ignore
                from flow_engine.visual_judge import VisualJudge  # type: ignore

                mods["VideoAssembler"] = VideoAssembler
                mods["VisualJudge"] = VisualJudge
            except Exception:
                pass
            try:
                from adapters import AdapterRegistry  # type: ignore

                mods["AdapterRegistry"] = AdapterRegistry
            except Exception:
                pass
            mods["available"] = True
        except Exception:
            try:
                import flow_engine  # type: ignore

                for attr in ("FlowStudioConfig", "FlowClient", "BatchRunner", "VideoAssembler", "VisualJudge"):
                    if hasattr(flow_engine, attr):
                        mods[attr] = getattr(flow_engine, attr)
                mods["available"] = any(k in mods for k in ("FlowClient", "BatchRunner"))
            except Exception:
                pass
        return mods

    def _build_config_obj(self) -> Any:
        cfg_cls = self._flow_engine_modules.get("FlowStudioConfig")
        if cfg_cls is not None and hasattr(cfg_cls, "from_env"):
            try:
                return cfg_cls.from_env()
            except Exception:
                pass
        return None

    def _default_settings(self) -> dict[str, Any]:
        cfg = self.config_obj
        if cfg is not None and getattr(cfg, "cdp_ports", None):
            ports = [int(p) for p in cfg.cdp_ports]
        else:
            env_ports = os.environ.get("FLOW_CDP_PORTS", "9225-9236").strip()
            ports = _parse_ports_spec(env_ports)
        out_dir = str(getattr(cfg, "output_dir", None) or (self.data_dir / "outputs"))
        return {
            "cdp_ports": ports,
            "default_model": getattr(cfg, "default_video_model", DEFAULT_VEO_MODEL) or DEFAULT_VEO_MODEL,
            "pilot_count": DEFAULT_PILOT_COUNT,
            "pilot_first_required": True,
            "allow_paid_model": False,
            "webhook_url": os.environ.get("FLOW_WEBHOOK_URL", "").strip(),
            "hub_upload_url": os.environ.get("FLOW_HUB_UPLOAD_URL", "").strip(),
            "output_dir": out_dir,
        }

    def _load_settings(self) -> dict[str, Any]:
        base = self._default_settings()
        if self.settings_file.exists():
            try:
                saved = json.loads(self.settings_file.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    base.update(saved)
            except Exception:
                pass
        return base

    def save_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            merged = dict(self._settings)
            if "cdp_ports" in updates:
                merged["cdp_ports"] = _parse_ports_spec(updates["cdp_ports"])
            for key in ("webhook_url", "hub_upload_url", "output_dir"):
                if key in updates and updates[key] is not None:
                    merged[key] = str(updates[key]).strip()
            if "allow_paid_model" in updates:
                merged["allow_paid_model"] = bool(updates["allow_paid_model"])
            if "pilot_first_required" in updates:
                merged["pilot_first_required"] = bool(updates["pilot_first_required"])
            if "default_model" in updates and updates["default_model"]:
                requested = str(updates["default_model"]).strip()
                merged["default_model"] = requested if merged["allow_paid_model"] else DEFAULT_VEO_MODEL
            self._settings = merged
            self.settings_file.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
            return dict(self._settings)

    def get_settings(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._settings)

    def _load_jobs(self) -> None:
        if self.jobs_file.exists():
            try:
                data = json.loads(self.jobs_file.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    self._jobs = data
            except Exception:
                self._jobs = {}

    def _save_jobs(self) -> None:
        try:
            self.jobs_file.write_text(json.dumps(self._jobs, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def probe_cdp_ports(self) -> list[dict[str, Any]]:
        ports = self.get_settings().get("cdp_ports") or [9225]
        results: list[dict[str, Any]] = []
        for port in ports:
            entry: dict[str, Any] = {
                "port": int(port),
                "cdp_url": f"http://127.0.0.1:{port}",
                "reachable": False,
                "tabs": 0,
            }
            try:
                with socket.create_connection(("127.0.0.1", int(port)), timeout=0.2):
                    pass
                entry["reachable"] = True
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=0.5) as resp:
                    tabs = json.loads(resp.read().decode("utf-8", errors="replace"))
                    if isinstance(tabs, list):
                        entry["tabs"] = len(tabs)
            except Exception:
                pass
            results.append(entry)
        return results

    def get_engine_status(self) -> dict[str, Any]:
        cdp_probe = self.probe_cdp_ports()
        jobs = self.list_jobs()
        return {
            "flow_engine_available": bool(self._flow_engine_modules.get("available")),
            "execution_mode": (
                "flow_engine"
                if (self._flow_engine_modules.get("available") and any(c["reachable"] for c in cdp_probe))
                else "standalone_recipe_queue"
            ),
            "default_model": self._settings.get("default_model", DEFAULT_VEO_MODEL),
            "pilot_count": DEFAULT_PILOT_COUNT,
            "cdp_endpoints": cdp_probe,
            "active_cdp_count": sum(1 for c in cdp_probe if c["reachable"]),
            "total_jobs": len(jobs),
            "running_jobs": sum(1 for j in jobs if j.get("status") in ("queued", "running")),
            "approved_pilots": sum(1 for j in jobs if j.get("pilot_approved")),
            "adapters": {
                "registry_loaded": "AdapterRegistry" in self._flow_engine_modules,
                "webhook_configured": bool(self._settings.get("webhook_url")),
                "hub_configured": bool(self._settings.get("hub_upload_url")),
            },
        }

    def _emit_webhook_nonblocking(self, event: str, payload: dict[str, Any]) -> None:
        url = (self._settings.get("webhook_url") or "").strip()
        if not url or not url.startswith(("http://", "https://")):
            return

        def _send() -> None:
            try:
                req = urllib.request.Request(
                    url,
                    data=json.dumps({"event": event, "payload": payload}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=3.0) as resp:
                    resp.read()
            except Exception:
                pass

        threading.Thread(target=_send, daemon=True).start()

    def _sanitize_recipe_scenes(self, recipe: FormatRecipe) -> tuple[FormatRecipe, list[dict[str, Any]]]:
        findings_all: list[dict[str, Any]] = []
        updated_scenes: list[dict[str, Any]] = []
        for idx, sc in enumerate(recipe.scenes):
            sc_copy = dict(sc)
            dlg = str(sc_copy.get("dialogue") or sc_copy.get("speech") or "")
            act = str(sc_copy.get("action") or "")
            img_p = str(sc_copy.get("image_prompt") or "")
            s_dlg, s_act, s_img, rep = self.sanitizer.sanitize_scene_inputs(
                dialogue=dlg,
                visual_action=act,
                image_prompt=img_p,
                cta_mode=recipe.cta_mode,
            )
            if not recipe.preserve_exact_copy:
                sc_copy["dialogue"] = s_dlg
                if "speech" in sc_copy:
                    sc_copy["speech"] = s_dlg
                sc_copy["action"] = s_act
            if img_p:
                sc_copy["image_prompt"] = s_img
            sc_copy["sanitize_passed"] = rep.passed
            for f in rep.findings:
                findings_all.append({"scene": idx + 1, **f.model_dump()})
            updated_scenes.append(sc_copy)

        clean_recipe = recipe.model_copy(
            update={
                "scenes": updated_scenes,
                "safety_checked": True,
                "safety_findings_count": len(findings_all),
            }
        )
        return clean_recipe, findings_all

    def submit_pilot_batch(
        self,
        recipe: FormatRecipe,
        *,
        requested_model: str | None = None,
        count: int = DEFAULT_PILOT_COUNT,
        allow_paid_model: bool = False,
    ) -> dict[str, Any]:
        policy = self.sanitizer.enforce_execution_policy(
            requested_model=requested_model or recipe.model,
            requested_count=min(DEFAULT_PILOT_COUNT, max(1, int(count))),
            allow_paid_model=allow_paid_model,
            pilot_approved=False,
        )
        clean_recipe, findings = self._sanitize_recipe_scenes(recipe)
        batch_id = f"PILOT-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6].upper()}"

        job = {
            "id": batch_id,
            "kind": "pilot",
            "format_id": clean_recipe.format_id,
            "title": clean_recipe.name,
            "model": policy["model"],
            "count": policy["count"],
            "status": "queued",
            "pilot_approved": False,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "progress": f"Pre-flight sanitized ({len(findings)} notes) · {policy['count']} pilot(s) queued on {policy['model']}",
            "policy_warnings": policy["warnings"],
            "safety_findings": findings,
            "recipe": clean_recipe.model_dump(),
            "items": [
                {
                    "index": i + 1,
                    "label": f"{clean_recipe.format_id}_P{i+1:02d}",
                    "status": "queued",
                    "scenes_total": len(clean_recipe.scenes),
                    "scenes_done": 0,
                }
                for i in range(policy["count"])
            ],
        }

        with self._lock:
            self._jobs[batch_id] = job
            self._save_jobs()

        self._dispatch_to_runner_async(batch_id, clean_recipe, policy["count"], policy["model"], is_pilot=True)
        self._emit_webhook_nonblocking("pilot_queued", {"batch_id": batch_id, "count": policy["count"], "model": policy["model"]})
        return job

    def approve_pilot_batch(self, batch_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(batch_id)
            if not job:
                return None
            job["pilot_approved"] = True
            if job.get("status") in ("queued", "ready_for_review"):
                job["status"] = "approved"
            job["approved_at"] = datetime.now(timezone.utc).isoformat()
            job["progress"] = "Pilots approved by operator — batch scaling unlocked."
            self._save_jobs()
            return dict(job)

    def scale_batch(
        self,
        *,
        pilot_batch_id: str,
        count: int = 20,
        requested_model: str | None = None,
        allow_paid_model: bool = False,
        recipe_override: FormatRecipe | None = None,
    ) -> tuple[bool, dict[str, Any] | str]:
        with self._lock:
            pilot_job = self._jobs.get(pilot_batch_id)
            if not pilot_job:
                return False, f"Pilot batch '{pilot_batch_id}' not found."
            pilot_approved = bool(pilot_job.get("pilot_approved"))
            base_recipe = recipe_override or FormatRecipe(**pilot_job["recipe"])

        policy = self.sanitizer.enforce_execution_policy(
            requested_model=requested_model or base_recipe.model,
            requested_count=count,
            allow_paid_model=allow_paid_model,
            pilot_approved=pilot_approved,
        )
        if not policy["allowed"]:
            return False, policy["block_reason"]

        clean_recipe, findings = self._sanitize_recipe_scenes(base_recipe)
        batch_id = f"BATCH-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6].upper()}"
        job = {
            "id": batch_id,
            "kind": "scale",
            "parent_pilot_id": pilot_batch_id,
            "format_id": clean_recipe.format_id,
            "title": f"{clean_recipe.name} (Scale x{policy['count']})",
            "model": policy["model"],
            "count": policy["count"],
            "status": "queued",
            "pilot_approved": True,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "progress": f"Scaled batch ({policy['count']} videos) queued on {policy['model']}",
            "policy_warnings": policy["warnings"],
            "safety_findings": findings,
            "recipe": clean_recipe.model_dump(),
            "items": [
                {
                    "index": i + 1,
                    "label": f"{clean_recipe.format_id}_V{i+1:03d}",
                    "status": "queued",
                    "scenes_total": len(clean_recipe.scenes),
                    "scenes_done": 0,
                }
                for i in range(policy["count"])
            ],
        }
        with self._lock:
            self._jobs[batch_id] = job
            self._save_jobs()

        self._dispatch_to_runner_async(batch_id, clean_recipe, policy["count"], policy["model"], is_pilot=False)
        self._emit_webhook_nonblocking("batch_scaled", {"batch_id": batch_id, "count": policy["count"], "model": policy["model"]})
        return True, job

    def submit_puzzle_launch(
        self,
        recipe: FormatRecipe,
        *,
        launch_mode: str = "pilots",
        count: int = DEFAULT_PILOT_COUNT,
        requested_model: str | None = None,
        allow_paid_model: bool = False,
        pilot_batch_id: str = "",
        confirm_scale: bool = False,
    ) -> tuple[bool, dict[str, Any] | str]:
        if launch_mode == "pilots" or int(count) <= DEFAULT_PILOT_COUNT:
            job = self.submit_pilot_batch(
                recipe,
                requested_model=requested_model,
                count=min(DEFAULT_PILOT_COUNT, max(1, int(count))),
                allow_paid_model=allow_paid_model,
            )
            return True, job

        if pilot_batch_id:
            return self.scale_batch(
                pilot_batch_id=pilot_batch_id,
                count=count,
                requested_model=requested_model,
                allow_paid_model=allow_paid_model,
                recipe_override=recipe,
            )

        if not confirm_scale:
            return (
                False,
                f"Pilot-first workflow: generate {DEFAULT_PILOT_COUNT} pilots first or pass confirm_scale=True / pilot_batch_id to launch {count} videos.",
            )

        policy = self.sanitizer.enforce_execution_policy(
            requested_model=requested_model or recipe.model,
            requested_count=count,
            allow_paid_model=allow_paid_model,
            pilot_approved=True,
        )
        clean_recipe, findings = self._sanitize_recipe_scenes(recipe)
        batch_id = f"PUZZLE-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6].upper()}"
        job = {
            "id": batch_id,
            "kind": "scale",
            "format_id": clean_recipe.format_id,
            "title": f"{clean_recipe.name} (Puzzle x{policy['count']})",
            "model": policy["model"],
            "count": policy["count"],
            "status": "queued",
            "pilot_approved": True,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "progress": f"Puzzle Board batch ({policy['count']}x {policy['model']}) queued",
            "policy_warnings": policy["warnings"],
            "safety_findings": findings,
            "recipe": clean_recipe.model_dump(),
            "items": [
                {
                    "index": i + 1,
                    "label": f"{clean_recipe.format_id}_V{i+1:03d}",
                    "status": "queued",
                    "scenes_total": len(clean_recipe.scenes),
                    "scenes_done": 0,
                }
                for i in range(policy["count"])
            ],
        }
        with self._lock:
            self._jobs[batch_id] = job
            self._save_jobs()

        self._dispatch_to_runner_async(batch_id, clean_recipe, policy["count"], policy["model"], is_pilot=False)
        self._emit_webhook_nonblocking("puzzle_batch_queued", {"batch_id": batch_id, "count": policy["count"], "model": policy["model"]})
        return True, job

    def _build_runner(self) -> Any:
        runner_cls = self._flow_engine_modules.get("BatchRunner")
        if runner_cls is None:
            return None
        client_cls = self._flow_engine_modules.get("FlowClient")
        reg_cls = self._flow_engine_modules.get("AdapterRegistry")
        cfg = self.config_obj
        client = client_cls(config=cfg) if client_cls is not None else None
        adapters = reg_cls.from_config(cfg) if (reg_cls is not None and hasattr(reg_cls, "from_config") and cfg is not None) else None
        try:
            return runner_cls(config=cfg, client=client, adapters=adapters)
        except TypeError:
            return runner_cls()

    def _dispatch_to_runner_async(
        self, batch_id: str, recipe: FormatRecipe, count: int, model: str, *, is_pilot: bool
    ) -> None:
        def _worker() -> None:
            cdp_reachable = any(c["reachable"] for c in self.probe_cdp_ports())
            runner = self._build_runner() if cdp_reachable else None
            if runner is not None:
                try:
                    with self._lock:
                        self._jobs[batch_id]["status"] = "running"
                        self._jobs[batch_id]["progress"] = f"Running via flow_engine.BatchRunner ({model})..."
                        self._save_jobs()
                    engine_recipe = recipe.to_flow_engine_dict()
                    if is_pilot and hasattr(runner, "run_pilots"):
                        result = runner.run_pilots(engine_recipe, count=count, model=model, dry_run=False)
                    elif hasattr(runner, "run_batch"):
                        result = runner.run_batch(engine_recipe, count=count, model=model, dry_run=False)
                    else:
                        result = {"status": "dispatched"}

                    def _to_dict(obj: Any) -> dict[str, Any]:
                        if hasattr(obj, "model_dump"):
                            return dict(obj.model_dump())
                        if isinstance(obj, dict):
                            return dict(obj)
                        if hasattr(obj, "__dict__"):
                            return dict(vars(obj))
                        return {}

                    # Extract structured BatchJob / VideoResult metrics
                    res_dict = _to_dict(result)
                    res_status = str(res_dict.get("status") or getattr(result, "status", "completed"))
                    completed_cnt = int(res_dict.get("completed_count", getattr(result, "completed_count", 0)) or 0)
                    failed_cnt = int(res_dict.get("failed_count", getattr(result, "failed_count", 0)) or 0)
                    res_error = str(res_dict.get("error") or getattr(result, "error", "") or "")
                    video_results = list(res_dict.get("results") or getattr(result, "results", None) or [])

                    with self._lock:
                        j = self._jobs[batch_id]
                        if video_results:
                            mapped_items: list[dict[str, Any]] = []
                            for idx_vr, vr in enumerate(video_results):
                                vr_d = _to_dict(vr)
                                v_ok = bool(vr_d.get("ok", False))
                                v_num = int(vr_d.get("video_index") or (idx_vr + 1))
                                mapped_items.append(
                                    {
                                        "index": v_num,
                                        "label": f"{recipe.format_id}_{'P' if is_pilot else 'V'}{v_num:02d}",
                                        "status": "completed" if v_ok else "failed",
                                        "output_path": str(vr_d.get("output_path") or ""),
                                        "duration_s": float(vr_d.get("duration_s") or 0.0),
                                        "elapsed_s": float(vr_d.get("elapsed_s") or 0.0),
                                        "error": str(vr_d.get("error") or ""),
                                        "qc_notes": list(vr_d.get("qc_notes") or []),
                                        "scenes_total": len(recipe.scenes),
                                        "scenes_done": len(recipe.scenes) if v_ok else 0,
                                    }
                                )
                            j["items"] = mapped_items

                        j["completed_count"] = completed_cnt
                        j["failed_count"] = failed_cnt
                        j["error"] = res_error
                        if res_status == "failed" or (completed_cnt == 0 and (video_results or "completed_count" in res_dict)):
                            j["status"] = "failed"
                            j["progress"] = f"Live BatchRunner failed ({completed_cnt}/{count} ok, {failed_cnt} failed): {res_error or 'see item errors'}"
                        else:
                            j["status"] = "ready_for_review" if is_pilot else "completed"
                            j["progress"] = f"BatchRunner finished: {completed_cnt}/{count} ready ({failed_cnt} failed)"
                        self._save_jobs()
                    return
                except Exception as exc:
                    with self._lock:
                        j = self._jobs[batch_id]
                        j["status"] = "failed"
                        j["error"] = str(exc)
                        j["progress"] = f"Live BatchRunner exception: {exc}"
                        for item in j.get("items", []):
                            item["status"] = "failed"
                            item["error"] = str(exc)
                        self._save_jobs()
                    return

            time.sleep(0.05)
            with self._lock:
                j = self._jobs.get(batch_id)
                if not j:
                    return
                for item in j.get("items", []):
                    item["status"] = "recipe_ready"
                    item["scenes_done"] = item["scenes_total"]
                j["status"] = "ready_for_review" if is_pilot else "completed"
                j["progress"] = (
                    f"Recipe compiled & sanitized ({count}x {model}) — ready for Chrome CDP execution / pilot review."
                )
                self._save_jobs()

        threading.Thread(target=_worker, daemon=True).start()

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._jobs.values())
        items.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)
        return items

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            j = self._jobs.get(job_id)
            return dict(j) if j else None

    def get_copilot_status(self) -> dict[str, Any]:
        try:
            from adapters.llm_copilot import LLMCopilot  # type: ignore

            client_cls = self._flow_engine_modules.get("FlowClient")
            client = client_cls(config=self.config_obj) if client_cls is not None else None
            try:
                cop = LLMCopilot(config=self.config_obj, flow_client=client)
            except TypeError:
                cop = LLMCopilot(config=self.config_obj)
            prov = (
                cop.active_provider()
                if hasattr(cop, "active_provider")
                else getattr(cop, "provider_name", "auto")
            )
            return {"available": True, "provider": str(prov)}
        except Exception:
            cdp_ok = any(c["reachable"] for c in self.probe_cdp_ports())
            return {
                "available": True,
                "provider": "flow_cdp" if cdp_ok else "offline_heuristic",
            }

    def run_copilot_chat(
        self,
        *,
        message: str,
        pinned_virals: list[dict[str, Any]],
        board_cards: list[dict[str, Any]],
        history: list[dict[str, Any]],
        language: str = "en",
    ) -> dict[str, Any]:
        try:
            from adapters.llm_copilot import LLMCopilot  # type: ignore

            client_cls = self._flow_engine_modules.get("FlowClient")
            client = client_cls(config=self.config_obj) if client_cls is not None else None
            try:
                cop = LLMCopilot(config=self.config_obj, flow_client=client)
            except TypeError:
                cop = LLMCopilot(config=self.config_obj)
            res = cop.brainstorm_chat(
                message=message,
                pinned_virals=pinned_virals,
                board_cards=board_cards,
                history=history,
                language=language,
            )
            if isinstance(res, dict) and res.get("ok"):
                return res
        except Exception:
            pass

        # Deterministic offline fallback so Chat Copilot works even with 0 API keys / no Chrome
        src_v = pinned_virals[0] if pinned_virals else None
        src_id = str(src_v.get("viral_id") or "") if src_v else ""
        src_code = str(src_v.get("format_code") or src_id or "Autoral") if src_v else "Autoral"
        topic = message.strip()[:70] or "daily kitchen ritual"

        if language == "pt":
            reply = (
                f"Analisei seu pedido ({topic})"
                + (f" com base no viral pinado {src_code}" if src_v else "")
                + ". Sugeri 4 cartões novos (Gancho, Mecanismo, Visual e CTA) prontos para jogar na Lousa e cruzar na Matriz:"
            )
            cards = [
                {
                    "column": "hook",
                    "title": f"Gancho Direto · {src_code}",
                    "text": f"Antes do seu café da manhã, olha o que acontece com uma colher disso para {topic}.",
                    "action": "Segura a colher com ingredientes acima do copo olhando direto para a lente.",
                    "source_viral_id": src_id,
                },
                {
                    "column": "mechanism",
                    "title": "Mecanismo Simples 24h",
                    "text": "Quando você acerta esse preparo logo cedo, o corpo responde sem picos e sem rotina complicada.",
                    "action": "Mistura suavemente em movimento contínuo mantendo os itens visíveis na bancada.",
                    "source_viral_id": src_id,
                },
                {
                    "column": "visual",
                    "title": "Cozinha Pastel · Enfermeira",
                    "text": "Cozinha doméstica clara em tons pastéis, bancada de mármore, tigela cerâmica branca e copo de vidro.",
                    "visual_prompt": "Lived-in home kitchen with off-white cabinets, marble counter, ceramic bowl, metal spoon, and clear water glass.",
                    "action": "Prepara e mistura os ingredientes na bancada em luz natural.",
                    "source_viral_id": src_id,
                },
                {
                    "column": "cta",
                    "title": "CTA Comentário Limpo",
                    "text": "Salva esse vídeo e comenta sim aqui embaixo que eu te envio o passo a passo.",
                    "action": "Apoia o copo na bancada com expressão confiante e direta.",
                    "source_viral_id": src_id,
                },
            ]
        else:
            reply = (
                f"Built fresh variations around '{topic}'"
                + (f" anchored on pinned viral {src_code} ({src_v.get('sales', 0)} sales)" if src_v else "")
                + ". Click any card below to drop it straight onto your 4-column board:"
            )
            cards = [
                {
                    "column": "hook",
                    "title": f"Pattern-Interrupt Hook · {src_code}",
                    "text": f"Before you start another complicated plan for {topic}, watch what one kitchen spoon does in warm water.",
                    "action": "Scoops baking soda cleanly into a clear glass of warm water mid-sentence.",
                    "source_viral_id": src_id,
                },
                {
                    "column": "mechanism",
                    "title": "Morning Absorption Mechanism",
                    "text": "Pairing gentle mineral hydration right after waking supports steady energy before your first meal.",
                    "action": "Stirs gently with continuous wrist-to-hand motion while keeping direct lens contact.",
                    "source_viral_id": src_id,
                },
                {
                    "column": "visual",
                    "title": "Daylight Pastel Counter · 24mm",
                    "text": "Bright everyday home kitchen with muted cream cabinets, stone countertop, ceramic bowl, and water glass.",
                    "visual_prompt": "Ordinary lived-in home kitchen with matte cream cabinets, side window daylight, ceramic bowl, spoon, and clear glass.",
                    "action": "Physically holds and stirs the glass and spoon on the counter.",
                    "source_viral_id": src_id,
                },
                {
                    "column": "cta",
                    "title": "Clean DM Keyword CTA",
                    "text": "Save this video, comment yes below, and follow so I can send you the exact morning steps.",
                    "action": "Rests the spoon beside the glass with a warm confident nod.",
                    "source_viral_id": src_id,
                },
            ]
        return {
            "ok": True,
            "provider": "offline_deterministic",
            "reply": reply,
            "suggested_cards": cards,
        }

    def generate_visual_preview(
        self,
        *,
        prompt: str,
        card_id: str = "",
        model: str = "BELUGA",
    ) -> dict[str, Any]:
        previews_dir = self.data_dir / "previews"
        previews_dir.mkdir(parents=True, exist_ok=True)
        safe_cid = "".join(ch if ch.isalnum() or ch in "_-" else "_" for ch in (card_id or "card"))[:24]
        filename = f"prev_{safe_cid}_{uuid4().hex[:6]}.jpg"
        dest_path = previews_dir / filename

        safe_prompt = self.sanitizer.ensure_anonymous_lock(
            self.sanitizer.sanitize_text(prompt, field="image_prompt").sanitized_text
        )

        client_cls = self._flow_engine_modules.get("FlowClient")
        cdp_reachable = any(c["reachable"] for c in self.probe_cdp_ports())
        if client_cls is not None and cdp_reachable:
            try:
                client = client_cls(config=self.config_obj)
                if hasattr(client, "generate_preview_image"):
                    res = client.generate_preview_image(safe_prompt, dest_path, model=model)
                    if isinstance(res, dict) and res.get("ok") and dest_path.exists():
                        return {
                            "ok": True,
                            "live": True,
                            "filename": filename,
                            "preview_url": f"/api/brainstorm/previews/{filename}",
                            "prompt_used": safe_prompt,
                        }
            except Exception:
                pass

        # Clean offline storyboard card preview via Pillow so UI preview never breaks
        try:
            import textwrap
            from PIL import Image, ImageDraw

            img = Image.new("RGB", (360, 480), (24, 24, 30))
            draw = ImageDraw.Draw(img)
            draw.rectangle([12, 12, 348, 468], outline=(253, 224, 71), width=2)
            draw.rectangle([12, 12, 348, 52], fill=(35, 35, 45))
            draw.text((22, 24), f"VISUAL PREVIEW ({model} · 24mm)", fill=(253, 224, 71))
            lines = textwrap.wrap(safe_prompt[:420], width=42)
            y = 70
            for ln in lines[:16]:
                draw.text((20, y), ln, fill=(228, 228, 231))
                y += 19
            draw.text((20, 438), "Connect Chrome Flow for live image render", fill=(161, 161, 170))
            img.save(str(dest_path), format="JPEG", quality=88)
        except Exception as exc:
            return {"ok": False, "error": f"Failed to render preview: {exc}"}

        return {
            "ok": True,
            "live": False,
            "filename": filename,
            "preview_url": f"/api/brainstorm/previews/{filename}",
            "prompt_used": safe_prompt,
        }

    def submit_matrix_launch(
        self,
        *,
        format_name: str,
        variations: list[dict[str, Any]],
        recipes: list[dict[str, Any]],
        flow_engine_recipes: list[dict[str, Any]],
        count_per_variation: int = 1,
        requested_model: str | None = None,
        allow_paid_model: bool = False,
    ) -> dict[str, Any]:
        policy = self.sanitizer.enforce_execution_policy(
            requested_model=requested_model or DEFAULT_VEO_MODEL,
            requested_count=max(1, len(recipes) * max(1, int(count_per_variation))),
            allow_paid_model=allow_paid_model,
            pilot_approved=True,
        )
        safe_model = policy["model"]
        batch_id = f"MATRIX-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6].upper()}"

        items: list[dict[str, Any]] = []
        for idx, var in enumerate(variations, start=1):
            items.append(
                {
                    "index": idx,
                    "label": var.get("format_id") or f"M{idx:02d}",
                    "title": var.get("title") or f"Variation #{idx}",
                    "status": "queued",
                    "scenes_total": len(recipes[idx - 1].get("scenes") or []) if idx - 1 < len(recipes) else 3,
                    "scenes_done": 0,
                }
            )

        job = {
            "id": batch_id,
            "kind": "matrix",
            "format_id": format_name,
            "title": f"{format_name} ({len(variations)} variações x {count_per_variation})",
            "model": safe_model,
            "count": len(variations) * max(1, int(count_per_variation)),
            "status": "queued",
            "pilot_approved": True,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "progress": f"Matrix queued: {len(variations)} variations on {safe_model} (preserve_exact_copy=True)",
            "items": items,
            "recipes_count": len(recipes),
        }

        with self._lock:
            self._jobs[batch_id] = job
            self._save_jobs()

        def _worker() -> None:
            cdp_reachable = any(c["reachable"] for c in self.probe_cdp_ports())
            runner = self._build_runner() if cdp_reachable else None
            if runner is not None:
                try:
                    with self._lock:
                        self._jobs[batch_id]["status"] = "running"
                        self._jobs[batch_id]["progress"] = f"Running Matrix ({len(flow_engine_recipes)} variations) via BatchRunner..."
                        self._save_jobs()
                    if hasattr(runner, "run_matrix"):
                        result = runner.run_matrix(
                            flow_engine_recipes,
                            count_per_variation=max(1, int(count_per_variation)),
                            model=safe_model,
                            dry_run=False,
                        )
                    else:
                        results_acc = []
                        for r_item in flow_engine_recipes:
                            results_acc.append(runner.run_batch(r_item, count=max(1, int(count_per_variation)), model=safe_model, dry_run=False))
                        result = {"status": "completed", "completed_count": len(results_acc), "failed_count": 0}

                    res_dict = result.model_dump() if hasattr(result, "model_dump") else (dict(result) if isinstance(result, dict) else {})
                    res_status = str(res_dict.get("status") or getattr(result, "status", "completed"))
                    completed_cnt = int(res_dict.get("completed_count", getattr(result, "completed_count", 0)) or 0)
                    failed_cnt = int(res_dict.get("failed_count", getattr(result, "failed_count", 0)) or 0)
                    res_error = str(res_dict.get("error") or getattr(result, "error", "") or "")
                    with self._lock:
                        j = self._jobs[batch_id]
                        j["completed_count"] = completed_cnt
                        j["failed_count"] = failed_cnt
                        j["error"] = res_error
                        if res_status == "failed" or completed_cnt == 0:
                            j["status"] = "failed"
                            j["progress"] = f"Matrix live failed: {res_error or 'see item errors'}"
                        else:
                            j["status"] = "completed"
                            j["progress"] = f"Matrix completed: {completed_cnt} ready ({failed_cnt} failed)"
                        self._save_jobs()
                    return
                except Exception as exc:
                    with self._lock:
                        j = self._jobs[batch_id]
                        j["status"] = "failed"
                        j["error"] = str(exc)
                        j["progress"] = f"Matrix BatchRunner exception: {exc}"
                        self._save_jobs()
                    return

            time.sleep(0.05)
            with self._lock:
                j = self._jobs.get(batch_id)
                if not j:
                    return
                for it in j.get("items", []):
                    it["status"] = "recipe_ready"
                    it["scenes_done"] = it["scenes_total"]
                j["status"] = "completed"
                j["progress"] = f"Matrix compiled & sanitized ({len(variations)} variations · {safe_model}) — ready for Chrome CDP."
                self._save_jobs()

        threading.Thread(target=_worker, daemon=True).start()
        self._emit_webhook_nonblocking("matrix_queued", {"batch_id": batch_id, "variations": len(variations), "model": safe_model})
        return job
