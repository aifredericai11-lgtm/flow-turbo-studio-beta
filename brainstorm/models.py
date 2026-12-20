"""Pydantic schemas for the Brainstorming Room & Format Recipe export."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

DEFAULT_VEO_MODEL = "veo_3_1_i2v_lite_low_priority"
DEFAULT_PILOT_COUNT = 3


class SanitizeFinding(BaseModel):
    category: Literal[
        "UNSAFE_GENERATION",
        "SEXUAL",
        "AUDIO_FILTERED",
        "PROMINENT_PEOPLE",
        "QUALITY_RULE",
    ]
    severity: Literal["rewritten", "warning", "blocked"] = "rewritten"
    field: str = "prompt"
    matched: str
    replacement: str
    reason: str


class SanitizeReport(BaseModel):
    passed: bool = True
    modified: bool = False
    risk_level: Literal["low", "medium", "high"] = "low"
    findings: list[SanitizeFinding] = Field(default_factory=list)
    original_text: str = ""
    sanitized_text: str = ""
    blocked_reasons: list[str] = Field(default_factory=list)


class ViralReferenceInput(BaseModel):
    title: str = ""
    hook_summary: str = ""
    gesture: str = ""
    props: list[str] = Field(default_factory=list)
    camera_framing: str = ""
    has_presenter: bool = True
    presenter_sex: Literal["f", "m", "auto"] = "auto"
    secondary_person: str = ""
    transcript: str = ""
    scenes: list[dict[str, Any]] = Field(default_factory=list)


class BrainstormRequest(BaseModel):
    idea: str = Field(..., min_length=3, description="Raw creative idea, angle, or product description.")
    product_name: str = Field(default="Daily Wellness Ritual")
    niche: str = Field(default="wellness")
    target_audience: str = Field(default="Adults 35-65 seeking natural daily energy and routine support")
    language: Literal["en", "pt", "es", "de", "fr"] = "en"
    cta_mode: Literal["dm_keyword", "first_comment"] = "dm_keyword"
    cta_keyword: str = Field(default="yes")
    presenter_mode: Literal["auto", "female_nurse", "male_specialist", "pov_no_presenter", "custom"] = "auto"
    presenter_age: int = Field(default=46, ge=18, le=85)
    presenter_description: str = ""
    num_angles: int = Field(default=4, ge=3, le=5)
    num_scenes: int = Field(default=3, ge=2, le=5)
    model: str = Field(default=DEFAULT_VEO_MODEL)
    pilot_count: int = Field(default=DEFAULT_PILOT_COUNT, ge=1, le=10)
    allow_paid_model: bool = False
    reference: ViralReferenceInput | None = None


class CreativeConcept(BaseModel):
    id: str = Field(default_factory=lambda: f"angle_{uuid4().hex[:8]}")
    title: str
    hook_type: str
    hook_angle: str
    visual_setting: str
    mechanism: str
    cta_text: str
    cta_mode: Literal["dm_keyword", "first_comment"] = "dm_keyword"
    cta_keyword: str = "yes"
    target_emotion: str = "curiosity"
    props: list[str] = Field(default_factory=list)
    has_presenter: bool = True
    presenter_sex: Literal["f", "m", "none"] = "f"
    presenter_age: int = 46
    presenter_role: str = "registered nurse"
    presenter_outfit: str = ""
    secondary_person: str = ""
    estimated_duration_s: float = 18.0
    scene_drafts: list[dict[str, str]] = Field(default_factory=list)


class SceneSpec(BaseModel):
    number: int
    role: Literal["hook", "mechanism", "cta", "continuation"] = "hook"
    spoken_dialogue: str
    word_count: int = 0
    visual_action: str
    camera_framing: str
    props_in_use: list[str] = Field(default_factory=list)
    duration_seconds: float = 6.0
    image_prompt: str
    veo_prompt_json: str
    veo_prompt_dict: dict[str, Any] = Field(default_factory=dict)
    veo_compact_prompt: str = ""
    sanitize_report: SanitizeReport = Field(default_factory=SanitizeReport)


class Storyboard(BaseModel):
    id: str = Field(default_factory=lambda: f"sb_{uuid4().hex[:10]}")
    concept_id: str
    title: str
    product_name: str
    niche: str
    language: Literal["en", "pt", "es", "de", "fr"] = "en"
    cta_mode: Literal["dm_keyword", "first_comment"] = "dm_keyword"
    cta_keyword: str = "yes"
    has_presenter: bool = True
    presenter_sex: Literal["f", "m", "none"] = "f"
    presenter_age: int = 46
    presenter_role: str = "registered nurse"
    presenter_outfit: str = ""
    visual_setting: str = ""
    model: str = DEFAULT_VEO_MODEL
    pilot_count: int = DEFAULT_PILOT_COUNT
    voice_identity_lock: str = ""
    scenes: list[SceneSpec] = Field(default_factory=list)
    safety_summary: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class FormatRecipe(BaseModel):
    """Reusable JSON recipe compatible with BatchRunner and Studio UI."""

    schema_version: str = "1.0"
    format_id: str = Field(default_factory=lambda: f"FMT_{uuid4().hex[:8].upper()}")
    name: str
    description: str = ""
    product_name: str = ""
    niche: str = "wellness"
    language: Literal["en", "pt", "es", "de", "fr"] = "en"
    model: str = DEFAULT_VEO_MODEL
    pilot_first: bool = True
    pilot_count: int = DEFAULT_PILOT_COUNT
    batch_scale_default: int = 20
    aspect_ratio: str = "9:16"
    resolution: str = "720x1280"
    fps: int = 30
    caption_mode: Literal["cta_only", "none", "karaoke"] = "cta_only"
    cta_mode: Literal["dm_keyword", "first_comment"] = "dm_keyword"
    cta_keyword: str = "yes"
    presenter_policy: dict[str, Any] = Field(default_factory=dict)
    voice_lock: str = ""
    scenes: list[dict[str, Any]] = Field(default_factory=list)
    safety_checked: bool = True
    safety_findings_count: int = 0
    preserve_exact_copy: bool = False
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    metadata: dict[str, Any] = Field(default_factory=dict)

    def to_flow_engine_dict(self) -> dict[str, Any]:
        """Convert to exact schema expected by `flow_engine.models.FormatRecipe.from_input`."""
        subtitle_map = {"cta_only": "apenas_cta", "none": "sem_legenda", "karaoke": "karaoke"}
        engine_scenes: list[dict[str, Any]] = []
        total = len(self.scenes)
        for idx, sc in enumerate(self.scenes):
            is_cta = bool(sc.get("is_cta") or sc.get("role") == "cta" or (idx == total - 1 and total > 1))
            engine_scenes.append(
                {
                    "index": int(sc.get("index", idx)),
                    "image_prompt": str(sc.get("image_prompt") or ""),
                    "video_prompt": str(sc.get("video_prompt") or sc.get("veo_prompt_json") or ""),
                    "speech": str(sc.get("speech") or sc.get("dialogue") or ""),
                    "is_cta": is_cta,
                    "is_zero_face": not bool(self.presenter_policy.get("has_presenter", True)),
                    "aspect_video": int(sc.get("aspect_video", 1)),
                    "aspect_image": int(sc.get("aspect_image", 2)),
                    "layout": str(sc.get("layout") or "fullscreen"),
                    "primary_source_type": str(sc.get("primary_source_type") or "generated"),
                    "primary_media_path": str(sc.get("primary_media_path") or ""),
                    "primary_trim_start": float(sc.get("primary_trim_start") or 0.0),
                    "primary_duration_s": float(sc.get("primary_duration_s") or 6.0),
                    "audio_source": str(sc.get("audio_source") or "primary"),
                    "pip_position": str(sc.get("pip_position") or "bottom_right"),
                    "secondary_slot": sc.get("secondary_slot"),
                }
            )
        return {
            "format_id": self.format_id,
            "title": self.name,
            "language": self.language,
            "product": self.product_name,
            "cta_word": self.cta_keyword.upper(),
            "subtitle_style": subtitle_map.get(self.caption_mode, "apenas_cta"),
            "video_model": self.model,
            "image_model": "BELUGA",
            "has_person": bool(self.presenter_policy.get("has_presenter", True)),
            "preserve_exact_copy": self.preserve_exact_copy,
            "scenes": engine_scenes,
            "metadata": {
                **self.metadata,
                "pilot_first": self.pilot_first,
                "pilot_count": self.pilot_count,
                "batch_scale_default": self.batch_scale_default,
                "cta_mode": self.cta_mode,
                "preserve_exact_copy": self.preserve_exact_copy,
            },
        }


class ViralSceneItem(BaseModel):
    scene_index: int = 0
    role: str = "hook"
    spoken_copy: str = ""
    visual_prompt: str = ""
    action: str = ""
    camera: str = ""


class ViralCatalogItem(BaseModel):
    viral_id: str
    format_code: str = ""
    title: str = ""
    language: str = "en"
    niche: str = "wellness"
    sales: int = 0
    checkouts: int = 0
    vsl_visits: int = 0
    total_views: int = 0
    max_views: int = 0
    performance_tier: Literal["vendas", "viralizando", "teste", "seco"] = "teste"
    reason_pt: str = ""
    has_transcript: bool = False
    full_transcript: str = ""
    scenes: list[ViralSceneItem] = Field(default_factory=list)
    has_person: bool = True
    two_people: bool = False
    source: str = "catalog"
    metadata: dict[str, Any] = Field(default_factory=dict)


class SlotSourceInput(BaseModel):
    source_type: Literal["generated", "clip", "image"] = "generated"
    asset_id: str = ""
    media_path: str = ""
    trim_start: float = 0.0
    duration_s: float = 6.0
    image_prompt: str = ""
    video_prompt: str = ""
    speech: str = ""
    visual_description: str = ""
    action: str = ""
    persona: Literal["auto", "female_nurse", "male_specialist", "pov_no_presenter", "custom"] = "auto"


class PuzzleSceneInput(BaseModel):
    scene_index: int = 0
    role: Literal["hook", "mechanism", "cta", "continuation"] = "hook"
    speech: str = ""
    visual_description: str = ""
    visual_setting: str = ""
    action: str = ""
    props: list[str] = Field(default_factory=list)
    camera_framing: str = ""
    visual_preset: str = "kitchen_pastel"
    persona: Literal["auto", "female_nurse", "male_specialist", "pov_no_presenter", "custom"] = "auto"
    persona_description: str = ""
    source_viral_id: str = ""
    source_label: str = ""
    layout: Literal["fullscreen", "split_vertical", "split_horizontal", "pip"] = "fullscreen"
    primary_source_type: Literal["generated", "clip", "image"] = "generated"
    primary_asset_id: str = ""
    primary_media_path: str = ""
    primary_trim_start: float = 0.0
    primary_duration_s: float = 6.0
    audio_source: Literal["primary", "secondary", "mix"] = "primary"
    pip_position: Literal["top_right", "top_left", "bottom_right", "bottom_left"] = "bottom_right"
    secondary_slot: SlotSourceInput | None = None


class PuzzleBoardCompileRequest(BaseModel):
    format_name: str = Field(default="Custom Puzzle Mix")
    product_name: str = Field(default="Daily Wellness Ritual")
    niche: str = Field(default="wellness")
    language: Literal["en", "pt", "es", "de", "fr"] = "en"
    cta_mode: Literal["dm_keyword", "first_comment"] = "dm_keyword"
    cta_word: str = Field(default="YES")
    preserve_exact_copy: bool = True
    model: str = DEFAULT_VEO_MODEL
    pilot_count: int = DEFAULT_PILOT_COUNT
    allow_paid_model: bool = False
    scenes: list[PuzzleSceneInput] = Field(..., min_length=1)
