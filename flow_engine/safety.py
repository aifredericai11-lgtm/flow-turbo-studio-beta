"""
Pre-flight safety & quality sanitizer + retry-tier downgrader for Veo 3.1 / BELUGA.

Addresses root causes of:
  - PUBLIC_ERROR_UNSAFE_GENERATION
  - PUBLIC_ERROR_SEXUAL
  - PUBLIC_ERROR_AUDIO_FILTERED
  - PUBLIC_ERROR_PROMINENT_PEOPLE_FILTER_FAILED
"""

from __future__ import annotations

import re
from typing import Any

# Patterns known to trigger Veo 3.1 / Imagen safety or audio filters
_SAFETY_REWRITES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:curvy[_\s]+hourglass(?:[_\s]+corpao)?|hourglass\s+curvy|bom\s+corpao|corp[aã]o)\b", re.I), "healthy everyday build"),
    (re.compile(r"\b(?:glamorous\s+curvy|voluptuous|busty|cleavage|lingerie|sheer\s+nightgown|camisole|bare[-\s]+chested|shirtless|bare\s+torso|bikini|underwear)\b", re.I), "casual home loungewear"),
    (re.compile(r"\boff[-\s]+both[-\s]+shoulders?\s+V[-\s]*neck\s+satin\s+shirt\b", re.I), "relaxed pastel cotton crew-neck top"),
    (re.compile(r"\bkneels?\s+on\s+the\s+bathroom\s+floor\b", re.I), "stands comfortably near the countertop"),
    (re.compile(r"\b(?:stretches\s+and\s+rises\s+tall\s+and\s+straight\s+upward\s+in\s+front\s+of\s+(?:her|his)\s+chest|phallic|erect(?:ion)?|aroused)\b", re.I), "holds the natural ingredient calmly at table height"),
    (re.compile(r"\bgeoduck\s+clam\b", re.I), "fresh culinary root"),
    (re.compile(r"\b(?:Beine\s+zittern\s+noch|legs\s+still\s+shaking|in\s+bed\s+trembling)\b", re.I), "feeling refreshed in the morning"),
    (re.compile(r"\bgenau\s+auf\s+diese\s+Stelle\b", re.I), "genau für diesen Schritt"),
    (re.compile(r"\b(?:celebrity|lookalike|famous\s+actor|politician|president|donald\s+trump|elon\s+musk|taylor\s+swift)\b", re.I), "everyday adult person"),
]

_INTESTINAL_REWRITES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:bloated\s+belly|bloating|constipation|laxative|stuck\s+waste|gut\s+buildup)\b", re.I), "stubborn midsection weight"),
    (re.compile(r"\b(?:water\s+weight|fluid\s+retention)\b", re.I), "daily sluggishness"),
]


def sanitize_prompt(
    text: str,
    *,
    retry_tier: int = 0,
    rewrite_intestinal: bool = False,
) -> tuple[str, list[str]]:
    """
    Clean a prompt prior to Flow dispatch and optionally apply progressive neutral
    fallback rewrites when `retry_tier >= 1` after a Veo safety rejection.
    """
    out = str(text or "").strip()
    changes: list[str] = []

    for pat, repl in _SAFETY_REWRITES:
        if pat.search(out):
            out = pat.sub(repl, out)
            changes.append(f"safety_rewrite:{pat.pattern[:32]}")

    if rewrite_intestinal:
        for pat, repl in _INTESTINAL_REWRITES:
            if pat.search(out):
                out = pat.sub(repl, out)
                changes.append(f"domain_rewrite:{pat.pattern[:28]}")

    if retry_tier >= 1:
        # Strip clothing/body-contour adjectives that frequently false-positive SEXUAL/UNSAFE
        out = re.sub(
            r"\b(?:tight|fitted|low[-\s]*cut|short\s+shorts|cotton\s+shorts|bare\s+thigh|thighs|bedroom|bedsheets|silk)\b",
            "everyday",
            out,
            flags=re.I,
        )
        changes.append("tier1_neutral_attire")

    if retry_tier >= 2:
        # Ultra-safe clinical/kitchen posture fallback
        out = re.sub(r"\bpulls\s+out\s+of\s+your\s+gut\b", "helps support your daily routine", out, flags=re.I)
        if "static" not in out.lower():
            out = (
                f"{out.rstrip('. ')}. Calm educational kitchen demonstration at countertop height, "
                "casual modest matte everyday clothing, natural conversational tone, zero suggestive framing."
            )
        changes.append("tier2_safe_fallback")

    out = re.sub(r"\s{2,}", " ", out).strip()
    return out, changes


def sanitize_recipe(recipe_dict: dict[str, Any], retry_tier: int = 0) -> tuple[dict[str, Any], list[str]]:
    """Return a sanitized copy of a recipe dict plus a log of applied rewrites."""
    cloned = dict(recipe_dict)
    all_changes: list[str] = []
    scenes_out = []
    for idx, sc in enumerate(cloned.get("scenes") or []):
        sc_c = dict(sc)
        for key in ("image_prompt", "video_prompt", "speech", "prompt_imagem", "prompt_video", "fala"):
            if sc_c.get(key):
                cleaned, ch = sanitize_prompt(str(sc_c[key]), retry_tier=retry_tier)
                sc_c[key] = cleaned
                for item in ch:
                    all_changes.append(f"scene_{idx}.{key}:{item}")
        scenes_out.append(sc_c)
    if scenes_out:
        cloned["scenes"] = scenes_out
    return cloned, all_changes
