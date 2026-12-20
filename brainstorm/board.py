"""
4-Column Visual Brainstorming Board & Combinatorial Matrix Builder (`brainstorm/board.py`).

Persists board state in `data_dir / "brainstorm_board.json"` and compiles selected
cards (`hook` x `mechanism` x `visual` x `cta`) into `FormatRecipe` batches with
`preserve_exact_copy=True` and `veo_3_1_i2v_lite_low_priority` (0 credits).
"""

from __future__ import annotations

import itertools
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from .compiler import PromptCompiler
from .models import (
    DEFAULT_PILOT_COUNT,
    DEFAULT_VEO_MODEL,
    PuzzleBoardCompileRequest,
    PuzzleSceneInput,
)
from .viral_library import resolve_data_dir

BoardColumn = Literal["hook", "mechanism", "visual", "cta"]


class BoardCard(BaseModel):
    id: str = Field(default_factory=lambda: f"card_{uuid4().hex[:8]}")
    column: BoardColumn
    title: str
    text: str = ""
    visual_prompt: str = ""
    action: str = ""
    camera: str = ""
    persona: Literal["auto", "female_nurse", "male_specialist", "pov_no_presenter", "custom"] = "female_nurse"
    visual_preset: str = "kitchen_pastel"
    preview_image_url: str = ""
    source_viral_id: str = ""
    badge: str = ""
    selected: bool = True


class BrainstormBoardState(BaseModel):
    format_name: str = "Brainstorm Matrix Mix"
    product_name: str = "Daily Wellness Ritual"
    niche: str = "wellness"
    language: Literal["en", "pt", "es", "de", "fr"] = "en"
    cta_mode: Literal["dm_keyword", "first_comment"] = "dm_keyword"
    cta_word: str = "YES"
    max_matrix_variations: int = Field(default=24, ge=1, le=50)
    pinned_viral_ids: list[str] = Field(default_factory=list)
    cards: list[BoardCard] = Field(default_factory=list)
    chat_history: list[dict[str, Any]] = Field(default_factory=list)
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


def _default_starter_cards() -> list[BoardCard]:
    return [
        BoardCard(
            id="card_hook_1",
            column="hook",
            title="Spoon & Warm Lemon Hook",
            text="Stir one measured spoon of baking soda into warm lemon water before breakfast and watch your afternoon slump vanish.",
            action="Scoops baking soda with a metal spoon into a clear glass of warm water while speaking directly to camera.",
            badge="Starter · Hook",
            selected=True,
        ),
        BoardCard(
            id="card_hook_2",
            column="hook",
            title="5-Second Kitchen Check",
            text="Before you pour your morning coffee, look at what this simple thirty-second kitchen habit actually does.",
            action="Holds ceramic bowl and clear water glass at chest height mid-sentence.",
            badge="Starter · Hook",
            selected=False,
        ),
        BoardCard(
            id="card_mech_1",
            column="mechanism",
            title="Morning Hydration Balance",
            text="Supporting natural morning hydration steadies cravings before your first meal even hits the table.",
            action="Stirs mixture smoothly in clear glass with causal wrist-to-hand motion and direct eye contact.",
            badge="Starter · Mechanism",
            selected=True,
        ),
        BoardCard(
            id="card_vis_1",
            column="visual",
            title="Pastel Kitchen · Nurse 46y",
            text="Lived-in American home kitchen with neutral shaker cabinets, marble counter, ceramic bowl, and clear water glass.",
            visual_prompt="Lived-in American home kitchen with off-white shaker cabinets, marble counter, ceramic bowl, metal spoon, and clear water glass.",
            action="Actively scoops and stirs ingredients on the countertop while keeping natural eye contact.",
            camera="Front-facing 24mm smartphone framing, broad depth of field, zero zoom.",
            persona="female_nurse",
            visual_preset="kitchen_pastel",
            badge="Pastel 24mm",
            selected=True,
        ),
        BoardCard(
            id="card_cta_1",
            column="cta",
            title="DM Comment Yes CTA",
            text="Save this video, comment yes below, and follow so I can send you the exact morning steps.",
            action="Sets spoon neatly beside the glass on the counter with a confident, warm nod.",
            badge="Starter · CTA",
            selected=True,
        ),
    ]


class BoardManager:
    """Manages loading, saving, and compiling the 4-column Brainstorming Board & Matrix."""

    def __init__(self, data_dir: Path | None = None, compiler: PromptCompiler | None = None) -> None:
        self.data_dir = resolve_data_dir(data_dir)
        self.board_path = self.data_dir / "brainstorm_board.json"
        self.compiler = compiler or PromptCompiler()

    def load(self) -> BrainstormBoardState:
        if not self.board_path.exists():
            return BrainstormBoardState(cards=_default_starter_cards())
        try:
            raw = json.loads(self.board_path.read_text(encoding="utf-8"))
            state = BrainstormBoardState.model_validate(raw)
            if not state.cards:
                state.cards = _default_starter_cards()
            return state
        except Exception:
            return BrainstormBoardState(cards=_default_starter_cards())

    def save(self, state: BrainstormBoardState) -> BrainstormBoardState:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        state.updated_at = datetime.now(timezone.utc).isoformat()
        self.board_path.write_text(state.model_dump_json(indent=2), encoding="utf-8")
        return state

    def build_matrix_variations(
        self,
        state: BrainstormBoardState,
        *,
        max_variations: int | None = None,
        allow_paid_model: bool = False,
        model: str = DEFAULT_VEO_MODEL,
    ) -> dict[str, Any]:
        cap = max(1, min(50, int(max_variations or state.max_matrix_variations or 24)))

        hooks = [c for c in state.cards if c.column == "hook" and c.selected]
        mechanisms = [c for c in state.cards if c.column == "mechanism" and c.selected]
        visuals = [c for c in state.cards if c.column == "visual" and c.selected]
        ctas = [c for c in state.cards if c.column == "cta" and c.selected]

        counts = {
            "hooks": len(hooks),
            "mechanisms": len(mechanisms),
            "visuals": len(visuals),
            "ctas": len(ctas),
        }

        if not hooks or not mechanisms or not visuals:
            return {
                "ok": False,
                "error": "Selecione pelo menos 1 Gancho, 1 Mecanismo e 1 Visual na Lousa para montar a Matriz.",
                "counts": counts,
                "total_cartesian": 0,
                "variations": [],
                "recipes": [],
                "flow_engine_recipes": [],
            }

        cta_pool: list[BoardCard | None] = list(ctas) if ctas else [None]
        all_combos = list(itertools.product(hooks, mechanisms, visuals, cta_pool))
        total_cartesian = len(all_combos)
        selected_combos = all_combos[:cap]

        variations: list[dict[str, Any]] = []
        recipes: list[dict[str, Any]] = []
        flow_engine_recipes: list[dict[str, Any]] = []

        base_slug = re.sub(r"[^a-zA-Z0-9]+", "_", state.format_name).strip("_").upper()[:20] or "MATRIX"

        for idx, (hk, mech, vis, cta_card) in enumerate(selected_combos, start=1):
            vis_desc = (vis.visual_prompt or vis.text or "").strip()
            cam = vis.camera.strip() or "Front-facing 24mm smartphone counter framing, broad depth of field, zero zoom."

            scenes: list[PuzzleSceneInput] = [
                PuzzleSceneInput(
                    scene_index=0,
                    role="hook",
                    speech=hk.text.strip() or hk.title,
                    visual_description=vis_desc,
                    visual_setting=vis_desc,
                    action=hk.action.strip() or vis.action.strip(),
                    camera_framing=cam,
                    visual_preset=vis.visual_preset,
                    persona=vis.persona,
                    source_viral_id=hk.source_viral_id or vis.source_viral_id,
                    source_label=hk.badge or hk.title,
                ),
                PuzzleSceneInput(
                    scene_index=1,
                    role="mechanism",
                    speech=mech.text.strip() or mech.title,
                    visual_description=vis_desc,
                    visual_setting=vis_desc,
                    action=mech.action.strip() or vis.action.strip(),
                    camera_framing=cam,
                    visual_preset=vis.visual_preset,
                    persona=vis.persona,
                    source_viral_id=mech.source_viral_id or vis.source_viral_id,
                    source_label=mech.badge or mech.title,
                ),
            ]
            if cta_card is not None:
                scenes.append(
                    PuzzleSceneInput(
                        scene_index=2,
                        role="cta",
                        speech=cta_card.text.strip() or cta_card.title,
                        visual_description=vis_desc,
                        visual_setting=vis_desc,
                        action=cta_card.action.strip() or "Rests props calmly and nods warmly toward camera.",
                        camera_framing=cam,
                        visual_preset=vis.visual_preset,
                        persona=vis.persona,
                        source_viral_id=cta_card.source_viral_id or vis.source_viral_id,
                        source_label=cta_card.badge or cta_card.title,
                    )
                )

            req = PuzzleBoardCompileRequest(
                format_name=f"{base_slug}_M{idx:02d}",
                product_name=state.product_name,
                niche=state.niche,
                language=state.language,
                cta_mode=state.cta_mode,
                cta_word=state.cta_word,
                preserve_exact_copy=True,
                model=model if allow_paid_model else DEFAULT_VEO_MODEL,
                pilot_count=DEFAULT_PILOT_COUNT,
                allow_paid_model=allow_paid_model,
                scenes=scenes,
            )
            sb, recipe, meta = self.compiler.compile_puzzle_board(req)
            recipe_dict = recipe.model_dump()
            engine_dict = recipe.to_flow_engine_dict()
            recipe_dict["metadata"]["matrix_index"] = idx
            engine_dict["metadata"]["matrix_index"] = idx

            recipes.append(recipe_dict)
            flow_engine_recipes.append(engine_dict)
            variations.append(
                {
                    "index": idx,
                    "format_id": recipe.format_id,
                    "title": f"#{idx:02d} · {hk.title} + {mech.title} ({vis.title})",
                    "hook_title": hk.title,
                    "hook_text": scenes[0].speech,
                    "mechanism_title": mech.title,
                    "mechanism_text": scenes[1].speech,
                    "visual_title": vis.title,
                    "visual_preview_url": vis.preview_image_url,
                    "cta_title": cta_card.title if cta_card else "Sem CTA",
                    "cta_text": scenes[2].speech if cta_card else "",
                    "advisory_count": len(meta.get("advisory_warnings") or []),
                    "timing_alerts": meta.get("timing_alerts") or [],
                    "storyboard": sb.model_dump(),
                }
            )

        return {
            "ok": True,
            "counts": counts,
            "total_cartesian": total_cartesian,
            "capped_count": len(variations),
            "truncated": total_cartesian > len(variations),
            "variations": variations,
            "recipes": recipes,
            "flow_engine_recipes": flow_engine_recipes,
        }
