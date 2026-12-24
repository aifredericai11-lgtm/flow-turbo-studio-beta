"""
Structured data contracts shared across flow_engine, brainstorm, studio_ui, and adapters.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field


class SlotSource(BaseModel):
    source_type: Literal["generated", "clip", "image"] = "generated"
    media_path: str = ""
    trim_start: float = 0.0
    duration_s: float = 6.0
    image_prompt: str = ""
    video_prompt: str = ""
    speech: str = ""


class SceneSpec(BaseModel):
    index: int = 0
    image_prompt: str = ""
    end_image_prompt: str = ""
    use_end_frame: bool = False
    video_prompt: str = ""
    speech: str = ""
    is_cta: bool = False
    is_zero_face: bool = False
    two_people: bool = False
    check_legs: bool = False
    expected_max_faces: int | None = None
    max_allowed_hands: int | None = None
    anchor_scene_indices: list[int] | None = None
    min_duration_s: float | None = None
    max_duration_s: float | None = None
    aspect_video: int = 1  # 1 = 9:16, 2 = 16:9
    aspect_image: int = 2  # 2 = 9:16, 3 = 16:9
    reference_media_ids: list[str] = Field(default_factory=list)
    reference_image_paths: list[str] = Field(default_factory=list)
    layout: Literal["fullscreen", "split_vertical", "split_horizontal", "pip"] = "fullscreen"
    secondary_slot: SlotSource | None = None
    primary_source_type: Literal["generated", "clip", "image"] = "generated"
    primary_media_path: str = ""
    primary_trim_start: float = 0.0
    primary_duration_s: float = 6.0
    audio_source: Literal["primary", "secondary", "mix"] = "primary"
    pip_position: Literal["top_right", "top_left", "bottom_right", "bottom_left"] = "bottom_right"


class FormatRecipe(BaseModel):
    format_id: str
    title: str = ""
    language: str = "en"
    product: str = ""
    cta_word: str = ""
    subtitle_style: str = "none"
    video_model: str = "veo_3_1_i2v_lite_low_priority"
    image_model: str = "BELUGA"
    has_person: bool = True
    use_start_end_frames: bool = False
    preserve_exact_copy: bool = False
    scenes: list[SceneSpec] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def from_input(cls, raw: "FormatRecipe | dict[str, Any]") -> "FormatRecipe":
        if isinstance(raw, cls):
            return raw
        data = dict(raw)
        # Support friendly/legacy aliases cleanly
        if "format_id" not in data:
            data["format_id"] = str(data.get("fmt_code") or data.get("id") or data.get("name") or "custom_format")
        if "preserve_exact_copy" not in data and isinstance(data.get("metadata"), dict):
            if "preserve_exact_copy" in data["metadata"]:
                data["preserve_exact_copy"] = bool(data["metadata"]["preserve_exact_copy"])
        if "scenes" not in data and isinstance(data.get("takes"), list):
            scenes = []
            takes = data["takes"]
            for i, tk in enumerate(takes):
                scenes.append(
                    SceneSpec(
                        index=i,
                        image_prompt=str(tk.get("image_prompt") or tk.get("prompt_imagem") or ""),
                        video_prompt=str(tk.get("video_prompt") or tk.get("prompt_video") or ""),
                        speech=str(tk.get("speech") or tk.get("fala") or ""),
                        is_cta=bool(tk.get("is_cta") or (i == len(takes) - 1 and len(takes) > 1)),
                        is_zero_face=bool(tk.get("is_zero_face") or tk.get("mudo")),
                    )
                )
            data["scenes"] = scenes
        return cls.model_validate(data)


class VideoResult(BaseModel):
    job_id: str
    video_index: int
    ok: bool
    output_path: str = ""
    duration_s: float = 0.0
    elapsed_s: float = 0.0
    model_used: str = ""
    error: str = ""
    qc_notes: list[str] = Field(default_factory=list)
    dry_run: bool = False


class BatchJob(BaseModel):
    job_id: str
    format_id: str
    mode: str = "pilots"  # "pilots" | "batch"
    requested_count: int = 3
    completed_count: int = 0
    failed_count: int = 0
    status: str = "queued"  # "queued" | "running" | "completed" | "failed"
    video_model: str = "veo_3_1_i2v_lite_low_priority"
    dry_run: bool = False
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    updated_at: str = Field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    results: list[VideoResult] = Field(default_factory=list)
    error: str = ""
