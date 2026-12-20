"""
FastAPI Web Application & mountable APIRouter for Flow Studio Kit:
- Brainstorming Room (Idea -> Angles -> Editable 3-Scene Storyboard + AD06 JSON Inspector)
- Pre-Flight Safety & Quality Sanitizer API
- Live Engine Monitor, Pilot-First Gate & Batch Scaling
- Settings & Optional Adapters
"""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from fastapi import APIRouter, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from brainstorm.assets import AssetLibrary
from brainstorm.board import BoardManager, BrainstormBoardState
from brainstorm.generator import BrainstormEngine
from brainstorm.models import (
    DEFAULT_PILOT_COUNT,
    DEFAULT_VEO_MODEL,
    BrainstormRequest,
    CreativeConcept,
    FormatRecipe,
    PuzzleBoardCompileRequest,
    Storyboard,
)
from brainstorm.sanitizer import SafetySanitizer
from brainstorm.viral_library import ViralLibrary
from .engine_bridge import EngineBridge

STATIC_DIR = Path(__file__).resolve().parent / "static"


class StoryboardCompilePayload(BaseModel):
    concept: CreativeConcept
    language: str = "en"
    model: str = DEFAULT_VEO_MODEL
    pilot_count: int = DEFAULT_PILOT_COUNT
    allow_paid_model: bool = False
    product_name: str = ""
    niche: str = "wellness"
    custom_scenes: list[dict[str, Any]] | None = None
    variant_index: int = 0


class SanitizePayload(BaseModel):
    text: str = ""
    dialogue: str = ""
    visual_action: str = ""
    image_prompt: str = ""
    cta_mode: str = "dm_keyword"


class RecipeExportPayload(BaseModel):
    storyboard: Storyboard
    batch_scale_default: int = 20
    caption_mode: str = "cta_only"
    save_to_disk: bool = True


class PilotLaunchPayload(BaseModel):
    recipe: FormatRecipe
    model: str | None = DEFAULT_VEO_MODEL
    count: int = DEFAULT_PILOT_COUNT
    allow_paid_model: bool = False


class ScaleBatchPayload(BaseModel):
    pilot_batch_id: str
    count: int = 20
    model: str | None = DEFAULT_VEO_MODEL
    allow_paid_model: bool = False
    recipe: FormatRecipe | None = None


class SettingsUpdatePayload(BaseModel):
    cdp_ports: list[int] | str | None = None
    default_model: str | None = None
    allow_paid_model: bool | None = None
    pilot_first_required: bool | None = None
    webhook_url: str | None = None
    hub_upload_url: str | None = None
    output_dir: str | None = None


class ViralSyncPayload(BaseModel):
    recipes_file: str = ""
    sales_file: str = ""
    ranking_file: str = ""
    spy_db_file: str = ""


class PuzzleLaunchPayload(BaseModel):
    puzzle: PuzzleBoardCompileRequest
    launch_mode: str = "pilots"
    count: int = DEFAULT_PILOT_COUNT
    pilot_batch_id: str = ""
    confirm_scale: bool = False
    save_recipe: bool = True


class CopilotChatPayload(BaseModel):
    message: str
    pinned_viral_ids: list[str] = []
    board_cards: list[dict[str, Any]] = []
    history: list[dict[str, Any]] = []
    language: str = "en"


class VisualPreviewPayload(BaseModel):
    prompt: str = ""
    visual_setting: str = ""
    action: str = ""
    persona: str = "female_nurse"
    card_id: str = ""
    model: str = "BELUGA"


class MatrixLaunchPayload(BaseModel):
    board: BrainstormBoardState | None = None
    count_per_variation: int = 1
    model: str = DEFAULT_VEO_MODEL
    allow_paid_model: bool = False
    max_variations: int = 24


def _resolve_puzzle_assets(puzzle: PuzzleBoardCompileRequest, asset_library: AssetLibrary) -> PuzzleBoardCompileRequest:
    resolved_scenes = []
    for sc in puzzle.scenes:
        sc_c = sc.model_copy(deep=True)
        if sc_c.primary_asset_id and not sc_c.primary_media_path:
            sc_c.primary_media_path = asset_library.resolve_media_path(sc_c.primary_asset_id)
        if sc_c.secondary_slot is not None and sc_c.secondary_slot.asset_id and not sc_c.secondary_slot.media_path:
            sc_c.secondary_slot.media_path = asset_library.resolve_media_path(sc_c.secondary_slot.asset_id)
        resolved_scenes.append(sc_c)
    return puzzle.model_copy(update={"scenes": resolved_scenes})


def build_ui_router(
    *,
    recipes_dir: Path | None = None,
    data_dir: Path | None = None,
) -> tuple[APIRouter, BrainstormEngine, EngineBridge, SafetySanitizer, ViralLibrary, BoardManager, AssetLibrary]:
    router = APIRouter()
    sanitizer = SafetySanitizer()
    brainstorm_engine = BrainstormEngine(sanitizer=sanitizer, recipes_dir=recipes_dir)
    bridge = EngineBridge(data_dir=data_dir, sanitizer=sanitizer)
    viral_library = ViralLibrary(data_dir=bridge.data_dir)
    board_manager = BoardManager(data_dir=bridge.data_dir, compiler=brainstorm_engine.compiler)
    asset_library = AssetLibrary(data_dir=bridge.data_dir)

    @router.get("/health")
    def health() -> dict[str, Any]:
        status = bridge.get_engine_status()
        return {
            "status": "ok",
            "service": "flow-studio-ui",
            "default_model": DEFAULT_VEO_MODEL,
            "pilot_count": DEFAULT_PILOT_COUNT,
            "flow_engine_available": status["flow_engine_available"],
            "execution_mode": status["execution_mode"],
        }

    @router.get("/")
    def index() -> FileResponse:
        index_html = STATIC_DIR / "index.html"
        if not index_html.exists():
            raise HTTPException(status_code=404, detail="UI assets not found")
        return FileResponse(str(index_html))

    @router.post("/api/brainstorm/concepts")
    def generate_concepts(req: BrainstormRequest) -> dict[str, Any]:
        res = brainstorm_engine.brainstorm(req)
        return {"ok": True, **res}

    @router.post("/api/brainstorm/storyboard")
    def compile_storyboard(payload: StoryboardCompilePayload) -> dict[str, Any]:
        req_proxy = BrainstormRequest(
            idea=payload.concept.hook_angle or payload.concept.title,
            product_name=payload.product_name or "Custom Product",
            niche=payload.niche or "wellness",
            language=payload.language,  # type: ignore[arg-type]
            cta_mode=payload.concept.cta_mode,
            cta_keyword=payload.concept.cta_keyword,
            model=payload.model,
            pilot_count=payload.pilot_count,
            allow_paid_model=payload.allow_paid_model,
        )
        sb = brainstorm_engine.compile_concept(
            payload.concept,
            request=req_proxy,
            custom_scenes=payload.custom_scenes,
            variant_index=payload.variant_index,
        )
        return {"ok": True, "storyboard": sb.model_dump()}

    @router.post("/api/brainstorm/sanitize")
    def sanitize_prompts(payload: SanitizePayload) -> dict[str, Any]:
        if payload.text and not (payload.dialogue or payload.visual_action or payload.image_prompt):
            rep = sanitizer.sanitize_text(payload.text, field="prompt", is_audio=False)
            return {"ok": True, "report": rep.model_dump()}

        s_dlg, s_act, s_img, rep = sanitizer.sanitize_scene_inputs(
            dialogue=payload.dialogue,
            visual_action=payload.visual_action,
            image_prompt=payload.image_prompt,
            cta_mode=payload.cta_mode,
        )
        return {
            "ok": True,
            "sanitized": {
                "dialogue": s_dlg,
                "visual_action": s_act,
                "image_prompt": s_img,
            },
            "report": rep.model_dump(),
        }

    @router.post("/api/brainstorm/recipe")
    def export_recipe(payload: RecipeExportPayload) -> dict[str, Any]:
        recipe = brainstorm_engine.export_recipe(
            payload.storyboard,
            batch_scale_default=payload.batch_scale_default,
            caption_mode=payload.caption_mode,
        )
        saved_path = str(brainstorm_engine.save_recipe(recipe)) if payload.save_to_disk else ""
        return {"ok": True, "recipe": recipe.model_dump(), "saved_path": saved_path}

    @router.get("/api/brainstorm/recipes")
    def list_recipes() -> dict[str, Any]:
        return {"ok": True, "recipes": brainstorm_engine.list_recipes()}

    @router.get("/api/brainstorm/recipes/{format_id}")
    def get_recipe(format_id: str) -> dict[str, Any]:
        try:
            rec = brainstorm_engine.load_recipe(format_id)
            return {"ok": True, "recipe": rec.model_dump()}
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail=f"Recipe '{format_id}' not found")

    @router.post("/api/studio/pilot")
    def launch_pilots(payload: PilotLaunchPayload) -> dict[str, Any]:
        job = bridge.submit_pilot_batch(
            payload.recipe,
            requested_model=payload.model,
            count=payload.count,
            allow_paid_model=payload.allow_paid_model,
        )
        return {"ok": True, "job": job}

    @router.post("/api/studio/pilot/{batch_id}/approve")
    def approve_pilots(batch_id: str) -> dict[str, Any]:
        job = bridge.approve_pilot_batch(batch_id)
        if not job:
            raise HTTPException(status_code=404, detail=f"Pilot batch '{batch_id}' not found")
        return {"ok": True, "job": job}

    @router.post("/api/studio/scale")
    def scale_batch(payload: ScaleBatchPayload) -> JSONResponse:
        ok, res = bridge.scale_batch(
            pilot_batch_id=payload.pilot_batch_id,
            count=payload.count,
            requested_model=payload.model,
            allow_paid_model=payload.allow_paid_model,
            recipe_override=payload.recipe,
        )
        if not ok:
            return JSONResponse({"ok": False, "error": res}, status_code=400)
        return JSONResponse({"ok": True, "job": res})

    @router.get("/api/jobs")
    def list_jobs() -> dict[str, Any]:
        return {"ok": True, "jobs": bridge.list_jobs()}

    @router.get("/api/jobs/{job_id}")
    def get_job(job_id: str) -> dict[str, Any]:
        job = bridge.get_job(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        return {"ok": True, "job": job}

    @router.get("/api/engine/status")
    def engine_status() -> dict[str, Any]:
        return {"ok": True, **bridge.get_engine_status()}

    @router.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        return {"ok": True, "settings": bridge.get_settings()}

    @router.post("/api/settings")
    def update_settings(payload: SettingsUpdatePayload) -> dict[str, Any]:
        updates = {k: v for k, v in payload.model_dump().items() if v is not None}
        saved = bridge.save_settings(updates)
        return {"ok": True, "settings": saved}

    # ── Viral Library & Puzzle Board API ───────────────────────────────────

    @router.get("/api/virals")
    def list_virals(
        q: str = "",
        language: str = "",
        performance_tier: str = "",
        niche: str = "",
        has_transcript: bool | None = None,
        sort_by: str = "sales",
        limit: int = 100,
    ) -> dict[str, Any]:
        items = viral_library.list_virals(
            q=q,
            language=language,
            performance_tier=performance_tier,
            niche=niche,
            has_transcript=has_transcript,
            sort_by=sort_by,
            limit=limit,
        )
        return {"ok": True, "count": len(items), "items": [it.model_dump() for it in items]}

    @router.get("/api/virals/{viral_id}")
    def get_viral(viral_id: str) -> dict[str, Any]:
        item = viral_library.get_viral(viral_id)
        if not item:
            raise HTTPException(status_code=404, detail=f"Viral '{viral_id}' not found")
        return {"ok": True, "item": item.model_dump()}

    @router.post("/api/virals/sync")
    def sync_virals(payload: ViralSyncPayload | None = None) -> dict[str, Any]:
        pl = payload or ViralSyncPayload()
        return viral_library.sync_via_adapter(
            recipes_file=pl.recipes_file,
            sales_file=pl.sales_file,
            ranking_file=pl.ranking_file,
            spy_db_file=pl.spy_db_file,
        )

    @router.post("/api/virals/import-mp4")
    async def import_mp4_viral(
        request: Request,
        file: UploadFile | None = File(default=None),
        mp4_path: str = Form(default=""),
        title: str = Form(default=""),
        language: str = Form(default="auto"),
        niche: str = Form(default="wellness"),
        format_code: str = Form(default=""),
    ) -> JSONResponse:
        target_path: Path | None = None
        if file is not None and file.filename:
            uploads_dir = bridge.data_dir / "uploads"
            uploads_dir.mkdir(parents=True, exist_ok=True)
            safe_name = re.sub(r"[^a-zA-Z0-9._-]+", "_", file.filename).strip("_") or "viral.mp4"
            target_path = uploads_dir / safe_name
            target_path.write_bytes(await file.read())
            title = title or Path(safe_name).stem
        elif mp4_path.strip():
            target_path = Path(mp4_path.strip())
        else:
            try:
                body = await request.json()
                if isinstance(body, dict) and body.get("mp4_path"):
                    target_path = Path(str(body["mp4_path"]))
                    title = str(body.get("title") or title)
                    language = str(body.get("language") or language)
                    niche = str(body.get("niche") or niche)
                    format_code = str(body.get("format_code") or format_code)
            except Exception:
                pass

        if target_path is None:
            return JSONResponse({"ok": False, "error": "Provide an .mp4 upload or mp4_path."}, status_code=400)

        res = viral_library.import_mp4(
            target_path,
            title=title or None,
            language=language,
            niche=niche,
            format_code=format_code or None,
        )
        if not res.get("ok"):
            return JSONResponse(res, status_code=400)
        return JSONResponse(res)

    @router.post("/api/puzzle/compile")
    def compile_puzzle(payload: PuzzleBoardCompileRequest) -> dict[str, Any]:
        resolved_payload = _resolve_puzzle_assets(payload, asset_library)
        sb, recipe, meta = brainstorm_engine.compiler.compile_puzzle_board(resolved_payload)
        return {
            "ok": True,
            "storyboard": sb.model_dump(),
            "recipe": recipe.model_dump(),
            "flow_engine_recipe": recipe.to_flow_engine_dict(),
            **meta,
        }

    @router.post("/api/puzzle/launch")
    def launch_puzzle(payload: PuzzleLaunchPayload) -> JSONResponse:
        resolved_puzzle = _resolve_puzzle_assets(payload.puzzle, asset_library)
        sb, recipe, meta = brainstorm_engine.compiler.compile_puzzle_board(resolved_puzzle)
        saved_path = str(brainstorm_engine.save_recipe(recipe)) if payload.save_recipe else ""
        ok, res = bridge.submit_puzzle_launch(
            recipe,
            launch_mode=payload.launch_mode,
            count=payload.count,
            requested_model=resolved_puzzle.model,
            allow_paid_model=resolved_puzzle.allow_paid_model,
            pilot_batch_id=payload.pilot_batch_id,
            confirm_scale=payload.confirm_scale,
        )
        if not ok:
            return JSONResponse({"ok": False, "error": res, "recipe": recipe.model_dump()}, status_code=400)
        return JSONResponse(
            {
                "ok": True,
                "job": res,
                "storyboard": sb.model_dump(),
                "recipe": recipe.model_dump(),
                "saved_path": saved_path,
                **meta,
            }
        )

    # ── Asset Upload & Elements Library API ────────────────────────────────

    @router.post("/api/assets/upload")
    async def upload_asset(file: UploadFile = File(...)) -> JSONResponse:
        if not file.filename:
            return JSONResponse({"ok": False, "error": "Missing filename"}, status_code=400)
        try:
            content = await file.read()
            item = asset_library.save_upload(file.filename, content)
            return JSONResponse({"ok": True, "asset": item.model_dump()})
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    @router.get("/api/assets")
    def list_assets(kind: str = "") -> dict[str, Any]:
        items = asset_library.list_assets(kind=kind)
        return {"ok": True, "count": len(items), "items": [it.model_dump() for it in items]}

    @router.get("/api/assets/file/{asset_id}")
    def serve_asset_file(asset_id: str) -> FileResponse:
        item = asset_library.get_asset(asset_id)
        if not item or not Path(item.file_path).is_file():
            raise HTTPException(status_code=404, detail="Asset not found")
        return FileResponse(item.file_path)

    @router.get("/api/assets/thumb/{asset_id}")
    def serve_asset_thumb(asset_id: str) -> FileResponse:
        item = asset_library.get_asset(asset_id)
        if not item:
            raise HTTPException(status_code=404, detail="Asset not found")
        target = Path(item.thumb_path) if item.thumb_path else Path(item.file_path)
        if not target.is_file():
            raise HTTPException(status_code=404, detail="Thumbnail not found")
        return FileResponse(str(target))

    # ── 3-Zone Brainstorming Board, AI Copilot, Visual Preview & Matrix ────

    @router.get("/api/brainstorm/board")
    def get_board() -> dict[str, Any]:
        state = board_manager.load()
        return {
            "ok": True,
            "board": state.model_dump(),
            "copilot": bridge.get_copilot_status(),
        }

    @router.post("/api/brainstorm/board")
    def save_board(state: BrainstormBoardState) -> dict[str, Any]:
        saved = board_manager.save(state)
        return {"ok": True, "board": saved.model_dump()}

    @router.post("/api/brainstorm/chat")
    def brainstorm_chat(payload: CopilotChatPayload) -> dict[str, Any]:
        pinned_items = []
        for vid in payload.pinned_viral_ids:
            found = viral_library.get_viral(vid)
            if found:
                pinned_items.append(found.model_dump())

        res = bridge.run_copilot_chat(
            message=payload.message,
            pinned_virals=pinned_items,
            board_cards=payload.board_cards,
            history=payload.history,
            language=payload.language,
        )
        return res

    @router.post("/api/brainstorm/visual-preview")
    def generate_visual_preview(payload: VisualPreviewPayload) -> JSONResponse:
        raw_prompt = payload.prompt.strip()
        if not raw_prompt:
            raw_prompt = brainstorm_engine.compiler.compile_image_prompt(
                scene_index=0,
                has_presenter=(payload.persona != "pov_no_presenter"),
                presenter_sex=("m" if payload.persona == "male_specialist" else "f"),
                visual_action=payload.action or "Actively holds and demonstrates everyday props on the counter",
                visual_setting=payload.visual_setting,
            )
        res = bridge.generate_visual_preview(
            prompt=raw_prompt,
            card_id=payload.card_id,
            model=payload.model,
        )
        status_code = 200 if res.get("ok") else 400
        return JSONResponse(res, status_code=status_code)

    @router.get("/api/brainstorm/previews/{filename}")
    def serve_visual_preview(filename: str) -> FileResponse:
        safe_name = Path(filename).name
        target = bridge.data_dir / "previews" / safe_name
        if not target.is_file():
            raise HTTPException(status_code=404, detail="Preview image not found")
        return FileResponse(str(target))

    @router.post("/api/brainstorm/matrix/preview")
    def preview_matrix(payload: BrainstormBoardState | None = None) -> JSONResponse:
        state = payload or board_manager.load()
        res = board_manager.build_matrix_variations(state)
        status_code = 200 if res.get("ok") else 400
        return JSONResponse(res, status_code=status_code)

    @router.post("/api/brainstorm/matrix/launch")
    def launch_matrix(payload: MatrixLaunchPayload) -> JSONResponse:
        state = payload.board or board_manager.load()
        board_manager.save(state)
        matrix = board_manager.build_matrix_variations(
            state,
            max_variations=payload.max_variations,
            allow_paid_model=payload.allow_paid_model,
            model=payload.model,
        )
        if not matrix.get("ok"):
            return JSONResponse(matrix, status_code=400)

        job = bridge.submit_matrix_launch(
            format_name=state.format_name,
            variations=matrix["variations"],
            recipes=matrix["recipes"],
            flow_engine_recipes=matrix["flow_engine_recipes"],
            count_per_variation=payload.count_per_variation,
            requested_model=payload.model,
            allow_paid_model=payload.allow_paid_model,
        )
        return JSONResponse(
            {
                "ok": True,
                "job": job,
                "counts": matrix["counts"],
                "total_cartesian": matrix["total_cartesian"],
                "capped_count": matrix["capped_count"],
                "variations": matrix["variations"],
            }
        )

    return router, brainstorm_engine, bridge, sanitizer, viral_library, board_manager, asset_library


def mount_ui(
    app: FastAPI,
    *,
    recipes_dir: Path | None = None,
    data_dir: Path | None = None,
) -> FastAPI:
    """Mounts the Studio UI router & static assets onto an existing FastAPI app."""
    ui_router, brainstorm_engine, bridge, sanitizer, viral_library, board_manager, asset_library = build_ui_router(
        recipes_dir=recipes_dir,
        data_dir=data_dir,
    )
    app.state.brainstorm_engine = brainstorm_engine
    app.state.engine_bridge = bridge
    app.state.sanitizer = sanitizer
    app.state.viral_library = viral_library
    app.state.board_manager = board_manager
    app.state.asset_library = asset_library
    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="studio_ui_static")
    app.include_router(ui_router)
    return app


router, _, _, _, _, _, _ = build_ui_router()


def create_app(
    *,
    recipes_dir: Path | None = None,
    data_dir: Path | None = None,
) -> FastAPI:
    app = FastAPI(
        title="Flow Studio Kit — Brainstorming Room & Engine UI",
        version="1.0.0",
        docs_url="/api/docs",
    )
    return mount_ui(app, recipes_dir=recipes_dir, data_dir=data_dir)


def run_server(host: str = "127.0.0.1", port: int = 8505) -> None:
    import uvicorn

    app = create_app()
    uvicorn.run(app, host=host, port=port, log_level="info")
