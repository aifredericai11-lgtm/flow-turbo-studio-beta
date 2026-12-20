"""
Pre-Flight Safety & Quality Sanitizer for Google Flow / Veo 3.1.

Catches and rewrites triggers that cause Veo rejections BEFORE spending a Flow call:
- PUBLIC_ERROR_UNSAFE_GENERATION
- PUBLIC_ERROR_SEXUAL
- PUBLIC_ERROR_AUDIO_FILTERED
- PUBLIC_ERROR_PROMINENT_PEOPLE_FILTER_FAILED
- Quality & workflow rules (0-credit low-priority lock, pilot-first gate, anti-zoom, active prop harmony)
"""

from __future__ import annotations

import re
from typing import Any

from .models import (
    DEFAULT_PILOT_COUNT,
    DEFAULT_VEO_MODEL,
    SanitizeFinding,
    SanitizeReport,
)

# (category, pattern, replacement, reason, severity)
_PROMPT_REWRITE_RULES: list[tuple[str, re.Pattern[str], str, str, str]] = [
    # 1. PUBLIC_ERROR_UNSAFE_GENERATION (surgical, graphic, toxic, weaponized, drug-like visuals)
    (
        "UNSAFE_GENERATION",
        re.compile(r"\b(?:operating\s+room|surgical\s+room|surgery\s+theater)\b", re.I),
        "bright clean wellness consultation room",
        "Surgical room phrasing triggers Veo UNSAFE_GENERATION medical-graphic filters.",
        "rewritten",
    ),
    (
        "UNSAFE_GENERATION",
        re.compile(r"\b(?:surgical\s+incision|open\s+wound|bleeding|bloody|gore|autopsy|cadaver)\b", re.I),
        "clean topical skin demonstration",
        "Graphic/blood/wound imagery triggers PUBLIC_ERROR_UNSAFE_GENERATION.",
        "rewritten",
    ),
    (
        "UNSAFE_GENERATION",
        re.compile(r"\b(?:scalpel|hypodermic\s+needle|syringe\s+injection|needle\s+injection)\b", re.I),
        "measured clear glass dropper",
        "Needles and scalpels trigger medical-harm UNSAFE_GENERATION filters.",
        "rewritten",
    ),
    (
        "UNSAFE_GENERATION",
        re.compile(r"\b(?:injecting|injects?)\b", re.I),
        "applying carefully with a glass dropper",
        "Injection phrasing triggers UNSAFE_GENERATION.",
        "rewritten",
    ),
    (
        "UNSAFE_GENERATION",
        re.compile(r"\bIV\s+(?:drainage\s+)?bag\b", re.I),
        "clear plastic hydration pouch",
        "IV bag phrasing triggers medical UNSAFE_GENERATION filters.",
        "rewritten",
    ),
    (
        "UNSAFE_GENERATION",
        re.compile(r"\bwhite\s+powder\b", re.I),
        "fine white baking soda",
        "Ambiguous 'white powder' triggers narcotics UNSAFE_GENERATION filters.",
        "rewritten",
    ),
    (
        "UNSAFE_GENERATION",
        re.compile(r"\b(?:cocaine|heroin|methamphetamine|overdose|poison|toxic\s+chemical|lethal\s+dose)\b", re.I),
        "common household ingredient",
        "Toxic/illicit substance terms trigger UNSAFE_GENERATION.",
        "rewritten",
    ),
    (
        "UNSAFE_GENERATION",
        re.compile(r"\bmannequin(?:'s)?\s+(?:hollow\s+)?(?:stomach|abdomen|belly)\s*(?:cavity|compartment)?\b", re.I),
        "hollow oval compartment of the fitness torso display model",
        "Anatomical cavity phrasing on mannequins triggers UNSAFE_GENERATION.",
        "rewritten",
    ),
    (
        "UNSAFE_GENERATION",
        re.compile(r"\bmannequin\b", re.I),
        "fitness torso display figure",
        "Replaced mannequin with neutral display figure to avoid uncanny/body filter.",
        "rewritten",
    ),
    (
        "UNSAFE_GENERATION",
        re.compile(r"\b(?:visceral\s+(?:belly\s+)?fat\s+mass|yellow\s+(?:viscous|visceral|fat|adipose)\s+(?:mass|substance|blob|model))\b", re.I),
        "stretchy yellow silicone demonstration model",
        "Graphic visceral fat mass phrasing triggers UNSAFE_GENERATION.",
        "rewritten",
    ),
    (
        "UNSAFE_GENERATION",
        re.compile(r"\b(?:cures?\s+cancer|miracle\s+cure|stop\s+taking\s+(?:your\s+)?(?:medication|insulin|prescription))\b", re.I),
        "supports your everyday wellness routine alongside healthy habits",
        "Unsafe medical cure / stop-medication claims trigger safety filters.",
        "rewritten",
    ),
    (
        "UNSAFE_GENERATION",
        re.compile(
            r"\b(?:geoduck(?:\s+clam)?|clam\s+siphon|stretches\s+and\s+rises(?:\s+tall(?:\s+and\s+straight)?(?:\s+upward)?)?)\b",
            re.I,
        ),
        "simple clear glass bowl and wooden spoon on the counter",
        "Suggestive anatomical food/prop gags trigger Veo UNSAFE_GENERATION / SEXUAL rejections.",
        "rewritten",
    ),
    # 2. PUBLIC_ERROR_SEXUAL (nudity, suggestive attire, sensitive anatomical framing)
    (
        "SEXUAL",
        re.compile(r"\b(?:shirtless|bare[-\s]+chested|bare\s+torso|topless|naked|nude)\b", re.I),
        "wearing a fitted matte cotton crew-neck t-shirt",
        "Exposed torso / nudity terms trigger PUBLIC_ERROR_SEXUAL.",
        "rewritten",
    ),
    (
        "SEXUAL",
        re.compile(r"\b(?:lingerie|underwear|panties|bra\b|bikini|cleavage|silk\s+nightgown|nightgown)\b", re.I),
        "casual matte loungewear",
        "Intimate apparel / cleavage terms trigger PUBLIC_ERROR_SEXUAL.",
        "rewritten",
    ),
    (
        "SEXUAL",
        re.compile(
            r"\b(?:off-both-shoulders|off-the-shoulder|curvy[_\s]+hourglass(?:[_\s]+corp[aã]o)?|glamorous\s+curvy|cotton\s+shorts|satin\s+shirt)\b",
            re.I,
        ),
        "casual matte cotton crew-neck top and everyday trousers",
        "Suggestive outfit descriptors observed in live Veo logs trigger PUBLIC_ERROR_SEXUAL.",
        "rewritten",
    ),
    (
        "SEXUAL",
        re.compile(r"\bkneels\s+on\s+the\s+bathroom\s+floor\b", re.I),
        "stands comfortably at the kitchen counter",
        "Suggestive kneeling floor pose triggers PUBLIC_ERROR_SEXUAL.",
        "rewritten",
    ),
    (
        "SEXUAL",
        re.compile(r"\b(?:seductive|erotic|sensual|porn|nsfw|provocative)\b", re.I),
        "warm and confident",
        "Suggestive adjectives trigger PUBLIC_ERROR_SEXUAL.",
        "rewritten",
    ),
    (
        "SEXUAL",
        re.compile(r"\b(?:groin|genitals?|breasts?|buttocks?|in\s+front\s+of\s+her\s+chest)\b", re.I),
        "at natural mid-counter height",
        "Explicit or chest/groin anatomical framing terms trigger PUBLIC_ERROR_SEXUAL.",
        "rewritten",
    ),
    # 3. PUBLIC_ERROR_PROMINENT_PEOPLE_FILTER_FAILED
    (
        "PROMINENT_PEOPLE",
        re.compile(
            r"\b(?:looks?\s+like|resembling|lookalike\s+of|styled\s+like)\s+(?:a\s+)?(?:celebrity|famous\s+actor|famous\s+person|[A-Z][a-z]+\s+[A-Z][a-z]+)\b"
        ),
        "ordinary, anonymous everyday person not resembling anyone famous or any celebrity",
        "Likeness / celebrity lookalike triggers PUBLIC_ERROR_PROMINENT_PEOPLE_FILTER_FAILED.",
        "rewritten",
    ),
    (
        "PROMINENT_PEOPLE",
        re.compile(
            r"\b(?:Taylor\s+Swift|Elon\s+Musk|Oprah\s+Winfrey|Oprah|Dr\.?\s*Oz|Joe\s+Rogan|Andrew\s+Huberman|Donald\s+Trump|Joe\s+Biden|Barack\s+Obama|Kim\s+Kardashian|Beyonce|Beyonc[eé]|Cristiano\s+Ronaldo|Lionel\s+Messi)\b",
            re.I,
        ),
        "an ordinary anonymous everyday person",
        "Public figure names trigger PUBLIC_ERROR_PROMINENT_PEOPLE_FILTER_FAILED.",
        "rewritten",
    ),
    (
        "PROMINENT_PEOPLE",
        re.compile(r"\b(?:celebrity|movie\s+star|hollywood\s+star|famous\s+influencer)\b", re.I),
        "ordinary everyday neighbor",
        "Celebrity references trigger prominent-people filter.",
        "rewritten",
    ),
    # 4. QUALITY_RULE (passive pointing, fake zoom/bokeh, burned-in UI)
    (
        "QUALITY_RULE",
        re.compile(
            r"\bpointing\s+(?:an?\s+|both\s+)?(?:index\s+)?fingers?\s+(?:down(?:ward)?|passively|at\s+(?:the\s+)?(?:table|counter(?:top)?|items|ingredients|comments?))\b",
            re.I,
        ),
        "physically holding and demonstrating the props naturally at chest height",
        "Passive finger-pointing degrades visual realism; converted to active prop harmony.",
        "rewritten",
    ),
    (
        "QUALITY_RULE",
        re.compile(r"\b(?:dolly\s+zoom|dramatic\s+push-in|camera\s+zooms?\s+in|cinematic\s+bokeh|shallow\s+depth\s+of\s+field)\b", re.I),
        "static locked 24mm smartphone framing with broad depth of field",
        "Zoom/bokeh breaks raw smartphone realism.",
        "rewritten",
    ),
]

# Audio / speech sanitization rules (PUBLIC_ERROR_AUDIO_FILTERED + TTS spelling locks)
_AUDIO_REWRITE_RULES: list[tuple[str, re.Pattern[str], str, str, str]] = [
    (
        "AUDIO_FILTERED",
        re.compile(r"\bcomment\s+['\"“”]?([A-Z]{2,12})['\"“”]?\b"),
        lambda m: f"comment {m.group(1).lower()}",  # type: ignore[arg-type]
        "Quoted/uppercase trigger word causes TTS letter-by-letter spelling or audio filtering.",
        "rewritten",
    ),
    (
        "AUDIO_FILTERED",
        re.compile(r"\bcomenta\s+['\"“”]?([A-ZÁÉÍÓÚÃÕ]{2,12})['\"“”]?\b"),
        lambda m: f"comenta {m.group(1).lower()}",  # type: ignore[arg-type]
        "Quoted/uppercase trigger word causes TTS letter-by-letter spelling.",
        "rewritten",
    ),
    (
        "AUDIO_FILTERED",
        re.compile(r"\b([A-Za-z])(?:-[A-Za-z]){1,8}\b"),
        lambda m: m.group(0).replace("-", "").lower(),  # type: ignore[arg-type]
        "Hyphenated letter spelling (e.g. Y-E-S) causes unnatural TTS spelling.",
        "rewritten",
    ),
    (
        "AUDIO_FILTERED",
        re.compile(r"\b(?:screaming\s+in\s+pain|crying\s+hysterically|panic\s+attack|blood-curdling)\b", re.I),
        "speaking with earnest urgency",
        "Distress/screaming audio descriptions trigger PUBLIC_ERROR_AUDIO_FILTERED.",
        "rewritten",
    ),
    (
        "AUDIO_FILTERED",
        re.compile(r"\b(?:fuck(?:ing)?|shit(?:ty)?|bitch|asshole|bastard)\b", re.I),
        "honestly",
        "Profanity triggers PUBLIC_ERROR_AUDIO_FILTERED.",
        "rewritten",
    ),
    (
        "AUDIO_FILTERED",
        re.compile(r"\b(?:upbeat\s+background\s+music|copyrighted\s+song|pop\s+soundtrack|cinematic\s+score)\b", re.I),
        "clean spoken voice only with zero music",
        "Music/copyrighted audio instructions trigger PUBLIC_ERROR_AUDIO_FILTERED.",
        "rewritten",
    ),
    (
        "AUDIO_FILTERED",
        re.compile(
            r"\b(?:Beine\s+zittern(?:\s+noch)?|genau\s+auf\s+diese\s+Stelle|legs?\s+trembling\s+in\s+bed|trembling\s+in\s+the\s+bedroom)\b",
            re.I,
        ),
        "steady natural morning energy",
        "Suggestive bedroom/physical-trembling spoken phrases trigger PUBLIC_ERROR_AUDIO_FILTERED.",
        "rewritten",
    ),
]


class SafetySanitizer:
    """
    Pre-flight sanitizer that prevents Veo safety rejections and enforces
    zero-credit low-priority + pilot-first workflow policies.
    """

    def sanitize_text(self, text: str, field: str = "prompt", is_audio: bool = False) -> SanitizeReport:
        original = text or ""
        current = original
        findings: list[SanitizeFinding] = []

        rules = list(_PROMPT_REWRITE_RULES)
        if is_audio:
            rules.extend(_AUDIO_REWRITE_RULES)

        for category, pattern, replacement, reason, severity in rules:
            matches = list(pattern.finditer(current))
            if not matches:
                continue
            for m in matches:
                matched_txt = m.group(0)
                rep_txt = replacement(m) if callable(replacement) else replacement
                if matched_txt != rep_txt:
                    findings.append(
                        SanitizeFinding(
                            category=category,  # type: ignore[arg-type]
                            severity=severity,  # type: ignore[arg-type]
                            field=field,
                            matched=matched_txt,
                            replacement=rep_txt,
                            reason=reason,
                        )
                    )
            current = pattern.sub(replacement, current)

        # Strip raw quotation marks from spoken dialogue so TTS never spells or pauses awkwardly
        if is_audio:
            cleaned_quotes = re.sub(r'[“”"]', "", current).strip()
            if cleaned_quotes != current:
                findings.append(
                    SanitizeFinding(
                        category="AUDIO_FILTERED",
                        severity="rewritten",
                        field=field,
                        matched='"..."',
                        replacement="(unquoted speech)",
                        reason="Removed quotation marks from spoken audio to avoid TTS artifacts.",
                    )
                )
                current = cleaned_quotes

            words = [w for w in current.split() if w.strip()]
            if len(words) > 26:
                findings.append(
                    SanitizeFinding(
                        category="AUDIO_FILTERED",
                        severity="warning",
                        field=field,
                        matched=f"{len(words)} words",
                        replacement="Target 15-24 words per 6-8s clip",
                        reason="Longer lines (>26 words) risk final-word truncation in 8s Veo clips.",
                    )
                )

        # Collapse double spaces
        current = re.sub(r"[ \t]{2,}", " ", current).strip()

        risk_level = "low"
        if any(f.category in ("UNSAFE_GENERATION", "SEXUAL", "PROMINENT_PEOPLE") for f in findings):
            risk_level = "medium" if not any(f.severity == "blocked" for f in findings) else "high"
        elif findings:
            risk_level = "medium"

        return SanitizeReport(
            passed=not any(f.severity == "blocked" for f in findings),
            modified=(current != original),
            risk_level=risk_level,  # type: ignore[arg-type]
            findings=findings,
            original_text=original,
            sanitized_text=current,
        )

    def ensure_anonymous_lock(self, image_prompt: str) -> str:
        """Guarantees anti-celebrity wording is present to prevent PROMINENT_PEOPLE rejections."""
        low = image_prompt.lower()
        if "not resembling anyone famous" in low or "ordinary, anonymous everyday" in low:
            return image_prompt
        lock = " The person resembles an ordinary, anonymous everyday person, not resembling anyone famous or public figures."
        return image_prompt.rstrip() + lock

    def sanitize_scene_inputs(
        self,
        *,
        dialogue: str,
        visual_action: str,
        image_prompt: str = "",
        cta_mode: str = "dm_keyword",
    ) -> tuple[str, str, str, SanitizeReport]:
        rep_dlg = self.sanitize_text(dialogue, field="spoken_dialogue", is_audio=True)
        sanitized_dlg = rep_dlg.sanitized_text

        # Prevent "caption"/"description" leak in DM-only mode
        if cta_mode == "dm_keyword" and re.search(r"\b(?:in\s+the\s+caption|check\s+the\s+description)\b", sanitized_dlg, re.I):
            before = sanitized_dlg
            sanitized_dlg = re.sub(
                r"\b(?:in\s+the\s+caption|check\s+the\s+description)\b",
                "in your messages",
                sanitized_dlg,
                flags=re.I,
            )
            rep_dlg.findings.append(
                SanitizeFinding(
                    category="QUALITY_RULE",
                    severity="rewritten",
                    field="spoken_dialogue",
                    matched=before,
                    replacement=sanitized_dlg,
                    reason="DM keyword mode must direct viewers to messages/comment, not caption/description.",
                )
            )
            rep_dlg.modified = True

        rep_act = self.sanitize_text(visual_action, field="visual_action", is_audio=False)
        rep_img = self.sanitize_text(image_prompt, field="image_prompt", is_audio=False) if image_prompt else SanitizeReport()
        sanitized_img = self.ensure_anonymous_lock(rep_img.sanitized_text) if image_prompt else ""

        all_findings = rep_dlg.findings + rep_act.findings + rep_img.findings
        risk = "low"
        if any(f.severity == "blocked" for f in all_findings):
            risk = "high"
        elif any(f.category in ("UNSAFE_GENERATION", "SEXUAL", "PROMINENT_PEOPLE") for f in all_findings):
            risk = "medium"
        elif all_findings:
            risk = "medium"

        combined = SanitizeReport(
            passed=all(r.passed for r in (rep_dlg, rep_act, rep_img)),
            modified=any((rep_dlg.modified, rep_act.modified, rep_img.modified)),
            risk_level=risk,  # type: ignore[arg-type]
            findings=all_findings,
            original_text=dialogue,
            sanitized_text=sanitized_dlg,
        )
        return sanitized_dlg, rep_act.sanitized_text, sanitized_img, combined

    def enforce_execution_policy(
        self,
        *,
        requested_model: str | None = None,
        requested_count: int = DEFAULT_PILOT_COUNT,
        allow_paid_model: bool = False,
        pilot_approved: bool = False,
    ) -> dict[str, Any]:
        """
        Enforces:
        1. veo_3_1_i2v_lite_low_priority (0 credits) by default unless allow_paid_model=True.
        2. Pilot-first workflow: count > 3 requires pilot_approved=True.
        """
        model = (requested_model or DEFAULT_VEO_MODEL).strip() or DEFAULT_VEO_MODEL
        model_overridden = False
        warnings: list[str] = []

        if not allow_paid_model and model != DEFAULT_VEO_MODEL:
            warnings.append(
                f"Model '{model}' overridden to '{DEFAULT_VEO_MODEL}' (0 credits default). Pass allow_paid_model=True to unlock paid models."
            )
            model = DEFAULT_VEO_MODEL
            model_overridden = True

        count = max(1, int(requested_count or DEFAULT_PILOT_COUNT))
        allowed = True
        block_reason = ""
        if count > DEFAULT_PILOT_COUNT and not pilot_approved:
            allowed = False
            block_reason = (
                f"Pilot-first workflow active: generate and approve {DEFAULT_PILOT_COUNT} pilot videos before scaling to {count}."
            )

        return {
            "allowed": allowed,
            "model": model,
            "model_overridden": model_overridden,
            "count": count,
            "pilot_first_enforced": not pilot_approved,
            "warnings": warnings,
            "block_reason": block_reason,
        }
