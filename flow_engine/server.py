"""
HTTP REST API server for Flow Studio Kit (`flow_engine/server.py`).

Exposes plug-and-play endpoints for external tools and automatically mounts
`studio_ui` (if installed/present in the workspace) on the same FastAPI app.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from adapters.base import AdapterRegistry
from flow_engine.client import FlowClient
from flow_engine.config import FlowStudioConfig
from flow_engine.hw import hardware_summary
from flow_engine.runner import BatchRunner
from flow_engine.safety import sanitize_prompt


class PilotsRequest(BaseModel):
    recipe: dict[str, Any]
    count: int = Field(default=3, ge=1, le=5)
    model: str | None = None
    dry_run: bool = False
    cdp_url: str | None = None


class BatchRequest(BaseModel):
    recipe: dict[str, Any]
    count: int = Field(default=10, ge=1, le=200)
    model: str | None = None
    dry_run: bool = False
    cdp_url: str | None = None


class ImageGenRequest(BaseModel):
    prompt: str
    refs: list[str] = Field(default_factory=list)
    model: str | None = None
    aspect: int = 2
    cdp_url: str | None = None


class VideoGenRequest(BaseModel):
    prompt: str
    first_frame_id: str | None = None
    last_frame_id: str | None = None
    refs: list[str] = Field(default_factory=list)
    model: str | None = None
    kind: str = "i2v"
    aspect: int = 1
    cdp_url: str | None = None


class SanitizeRequest(BaseModel):
    prompt: str
    retry_tier: int = 0


def create_app(config: FlowStudioConfig | None = None) -> FastAPI:
    cfg = config or FlowStudioConfig.from_env()
    cfg.ensure_dirs()
    client = FlowClient(cfg)
    adapters = AdapterRegistry.from_config(cfg)
    runner = BatchRunner(config=cfg, client=client, adapters=adapters)

    app = FastAPI(
        title="Flow Studio Kit API",
        version="0.5.4",
        description="Standalone Google Flow engine REST API + Studio UI",
    )
    app.state.config = cfg
    app.state.client = client
    app.state.adapters = adapters
    app.state.runner = runner

    @app.get("/health")
    def get_health() -> dict[str, Any]:
        return {
            "ok": True,
            "status": "ok",
            "version": "0.5.4",
            "hardware": hardware_summary(),
            "active_adapters": adapters.active_adapters,
        }

    @app.get("/api/v1/engine/status")
    def get_engine_status() -> dict[str, Any]:
        return {
            "ok": True,
            "config": cfg.to_public_dict(),
            "hardware": hardware_summary(),
            "flow": client.health(),
            "jobs": runner.get_status(),
        }

    @app.get("/api/v1/jobs")
    def list_jobs() -> dict[str, Any]:
        return {"ok": True, "jobs": runner.list_jobs()}

    @app.get("/api/v1/jobs/{job_id}")
    def get_job(job_id: str) -> dict[str, Any]:
        st = runner.get_status(job_id)
        if not st.get("ok"):
            raise HTTPException(status_code=404, detail=st.get("error", "Not found"))
        return st

    @app.post("/api/v1/jobs/pilots")
    def run_pilots(req: PilotsRequest) -> dict[str, Any]:
        job = runner.run_pilots(
            recipe=req.recipe,
            count=req.count,
            model=req.model,
            dry_run=req.dry_run,
            cdp_url=req.cdp_url,
        )
        return {"ok": True, "job": job.model_dump()}

    @app.post("/api/v1/jobs/batch")
    def run_batch(req: BatchRequest) -> dict[str, Any]:
        job = runner.run_batch(
            recipe=req.recipe,
            count=req.count,
            model=req.model,
            dry_run=req.dry_run,
            cdp_url=req.cdp_url,
        )
        return {"ok": True, "job": job.model_dump()}

    @app.post("/api/v1/safety/sanitize")
    def sanitize(req: SanitizeRequest) -> dict[str, Any]:
        cleaned, changes = sanitize_prompt(req.prompt, retry_tier=req.retry_tier)
        return {"ok": True, "prompt": cleaned, "changes": changes}

    @app.post("/api/v1/media/upload")
    async def upload_media(file: UploadFile = File(...), cdp_url: str | None = None) -> dict[str, Any]:
        suffix = Path(file.filename or "upload.jpg").suffix or ".jpg"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(await file.read())
            tmp_path = Path(tmp.name)
        try:
            return client.upload_media(tmp_path, cdp_url=cdp_url)
        finally:
            tmp_path.unlink(missing_ok=True)

    @app.post("/api/v1/media/image")
    def gen_image(req: ImageGenRequest) -> dict[str, Any]:
        cleaned, _ = sanitize_prompt(req.prompt)
        return client.generate_image(
            prompt=cleaned,
            refs=req.refs,
            model=req.model,
            aspect=req.aspect,
            cdp_url=req.cdp_url,
        )

    @app.post("/api/v1/media/video")
    def gen_video(req: VideoGenRequest) -> dict[str, Any]:
        cleaned, _ = sanitize_prompt(req.prompt)
        return client.generate_video(
            prompt=cleaned,
            first_frame_id=req.first_frame_id,
            last_frame_id=req.last_frame_id,
            refs=req.refs,
            model=req.model,
            kind=req.kind,
            aspect=req.aspect,
            cdp_url=req.cdp_url,
        )

    # Auto-mount studio_ui if present in the workspace
    try:
        import studio_ui  # type: ignore
        from studio_ui import app as studio_ui_app  # type: ignore

        if hasattr(studio_ui, "mount_ui"):
            studio_ui.mount_ui(app, recipes_dir=cfg.recipes_dir, data_dir=cfg.data_dir)
        elif hasattr(studio_ui_app, "mount_ui"):
            studio_ui_app.mount_ui(app, recipes_dir=cfg.recipes_dir, data_dir=cfg.data_dir)
        elif hasattr(studio_ui_app, "router"):
            app.include_router(studio_ui_app.router)
    except ImportError:
        pass

    return app
