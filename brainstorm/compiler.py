"""
Prompt Compiler for Flow Studio Kit:
1. Anti-AI Pastel Smartphone Image Prompts (Fusão Suprema V2 / ugc-raw-footage)
2. 11-Block Causal-Physics Veo 3.1 JSON Prompts (AD06)
"""

from __future__ import annotations

import json
import re
from typing import Any

from .models import (
    DEFAULT_PILOT_COUNT,
    DEFAULT_VEO_MODEL,
    CreativeConcept,
    FormatRecipe,
    PuzzleBoardCompileRequest,
    SanitizeReport,
    SceneSpec,
    Storyboard,
)
from .sanitizer import SafetySanitizer

_LANGUAGE_MAP: dict[str, dict[str, str]] = {
    "en": {
        "speech_lang": "Native American English (en-US).",
        "short_name": "American English",
        "lip_sync": "Accurate American English syllable-by-syllable lip-sync.",
        "pronunciation": "Natural contemporary American English pronunciation.",
        "cta_lock": "Never spell out trigger words letter-by-letter; pronounce 'comment yes' naturally.",
    },
    "pt": {
        "speech_lang": "Native Brazilian Portuguese (pt-BR).",
        "short_name": "Portuguese",
        "lip_sync": "Accurate Brazilian Portuguese syllable-by-syllable lip-sync.",
        "pronunciation": "Natural contemporary Brazilian Portuguese pronunciation.",
        "cta_lock": "Never spell out trigger words letter-by-letter; pronounce trigger words naturally as single words.",
    },
    "es": {
        "speech_lang": "Neutral Latin American Spanish (es-MX / es-US).",
        "short_name": "Spanish",
        "lip_sync": "Accurate Spanish syllable-by-syllable lip-sync.",
        "pronunciation": "Natural contemporary Latin American Spanish pronunciation (using 'tú').",
        "cta_lock": "Never spell out trigger words letter-by-letter; pronounce 'sí' naturally as a single word.",
    },
    "de": {
        "speech_lang": "Native German (de-DE / DE-AT-CH).",
        "short_name": "German",
        "lip_sync": "Accurate German syllable-by-syllable lip-sync.",
        "pronunciation": "Natural everyday German pronunciation (using informal 'du').",
        "cta_lock": "Pronounce every German word cleanly without spelling letters.",
    },
    "fr": {
        "speech_lang": "Native French (fr-FR / FR-BE-CH).",
        "short_name": "French",
        "lip_sync": "Accurate French syllable-by-syllable lip-sync.",
        "pronunciation": "Natural everyday French pronunciation.",
        "cta_lock": "Pronounce every French word cleanly without spelling letters.",
    },
}

_PASTEL_OUTFITS_F: tuple[str, ...] = (
    "a muted eucalyptus-sage matte cotton V-neck medical scrub top with soft lived-in fabric creases, a black clinical stethoscope draped naturally around her neck, and a plain clip-on nurse ID badge",
    "a washed dusty-plum matte cotton V-neck medical scrub top with zero gloss, a clinical stethoscope around her neck, and a small hospital RN badge",
    "a faded slate-blue matte cotton V-neck scrub top with natural fabric weave and soft collar folds, a stethoscope around her neck, and a clip-on RN badge",
    "a soft oatmeal-beige matte cotton knit cardigan worn open over a muted sage linen top",
)

_PASTEL_OUTFITS_M: tuple[str, ...] = (
    "a faded slate-blue matte cotton V-neck medical scrub top with soft lived-in fabric creases, a black clinical stethoscope around his neck, and a plain clip-on RN badge",
    "a washed heather-charcoal matte cotton henley shirt with matte texture and natural fabric folds",
    "a muted eucalyptus-sage matte cotton scrub top with a clinical stethoscope draped naturally over his shoulders",
)

_BONE_STRUCTURES: tuple[str, ...] = (
    "broad forehead, soft oval jawline, defined cheekbones, straight nose, natural unstyled eyebrows, and casual tied-back hair with loose flyaway strands at the temples",
    "soft square jawline, natural brow ridge, gentle smile lines around the eyes, straight nose, and shoulder-length hair pinned back loosely with stray wisps",
    "balanced cheekbones, natural rounded chin, warm expressive eyes, fine horizontal forehead lines when speaking, and neat everyday hair with natural flyaways",
)

_KITCHEN_SETTINGS: tuple[str, ...] = (
    "an ordinary lived-in home kitchen with neutral off-white shaker cabinets, a stainless refrigerator with everyday notes and magnets in the back, matte ceramic mugs, a drip coffee maker, and an overhead ceiling fixture near the top frame edge that clips naturally into a soft white bloom",
    "a natural everyday kitchen with matte cream cabinets, a side window casting neutral daylight across a stone countertop, a toaster and wooden cutting board visible at 2m depth, and a flush-mount ceiling lamp clipping gently under phone autoexposure",
    "a bright residential wellness room with neutral off-white walls, light wood shelving at 2m depth holding plain folders and glass jars, and a window on the side casting directional daylight while the far corner falls off into soft natural shadow",
)


class PromptCompiler:
    """
    Deterministic compiler producing:
    - Fusão Suprema V2 3-paragraph smartphone image prompts
    - AD06 11-block causal-physics Veo 3.1 JSON prompts
    All outputs pass through SafetySanitizer before returning.
    """

    def __init__(self, sanitizer: SafetySanitizer | None = None) -> None:
        self.sanitizer = sanitizer or SafetySanitizer()

    def build_voice_lock(self, *, sex: str = "f", age: int = 46, language: str = "en", role: str = "registered nurse") -> str:
        is_male = sex.lower().startswith("m")
        gender_word = "male" if is_male else "female"
        hz = 118 if is_male else 186
        lang_short = _LANGUAGE_MAP.get(language, _LANGUAGE_MAP["en"])["short_name"]
        return (
            f"Native {lang_short} {age}-year-old {gender_word} {role}, natural mid-register (~{hz} Hz), "
            "slightly textured everyday conversational voice with consistent pitch, timbre, and resonance across all clips."
        )

    def compile_image_prompt(
        self,
        *,
        scene_index: int,
        has_presenter: bool = True,
        presenter_sex: str = "f",
        presenter_age: int = 46,
        presenter_role: str = "registered nurse",
        presenter_outfit: str = "",
        visual_action: str = "",
        visual_setting: str = "",
        props: list[str] | None = None,
        secondary_person: str = "",
        variant_index: int = 0,
    ) -> str:
        is_male = presenter_sex.lower().startswith("m")
        pron = "He" if is_male else "She"
        poss = "his" if is_male else "her"
        gender_en = "man" if is_male else "woman"

        setting_txt = (visual_setting or _KITCHEN_SETTINGS[variant_index % len(_KITCHEN_SETTINGS)]).strip().rstrip(".")
        props_txt = ", ".join(props) if props else "a small white ceramic bowl, metal spoon, and clear water glass on the stone counter"

        if not has_presenter:
            mode_line = (
                "MODE: GENERATE_FROM_ZERO (single unretouched top-down smartphone frame captured mid-action)."
                if scene_index == 0
                else "MODE: EDIT_TARGET (continuous frame from the exact same smartphone video recording as reference photo 1; keep identical tabletop surface, lighting, and containers)."
            )
            return (
                "IMPORTANT: THIS IS IPHONE FOOTAGE!! KEEP THE SAME LIGHTING AND QUALITY. No text or UI in the image.\n\n"
                f"{mode_line} A candid first-person smartphone frame shows an ordinary adult's natural hands at chest-to-counter distance "
                f"actively demonstrating {props_txt}. {visual_action.strip().rstrip('.')}. Exactly one pair of adult hands (five natural fingers each) "
                "with realistic skin texture, fine knuckles, and zero airbrushing.\n\n"
                f"The tabletop and surrounding space show {setting_txt}, with real specular reflections on the stone counter and everyday ingredients showing physical signs of use. "
                "Captured on an ordinary 24mm smartphone camera with broad depth of field and zero synthetic Portrait bokeh. "
                "COLOR PIPELINE: Raw ungraded smartphone footage, straight-out-of-camera neutral white balance, no LUT, no warm filter, and no beauty smoothing."
            )

        outfit_pool = _PASTEL_OUTFITS_M if is_male else _PASTEL_OUTFITS_F
        outfit_txt = (presenter_outfit or outfit_pool[variant_index % len(outfit_pool)]).strip().rstrip(".")
        bone_txt = _BONE_STRUCTURES[variant_index % len(_BONE_STRUCTURES)]

        if scene_index == 0:
            mode_block = "MODE: GENERATE_FROM_ZERO (single unretouched smartphone video frame captured mid-recording)."
        else:
            mode_block = (
                "MODE: EDIT_TARGET (continuous frame from the exact same smartphone video recording as reference photo 1). "
                "PRESERVE: Keep the exact same presenter (identical face, bone structure, hair, age, skin tone, and matte pastel outfit), "
                "the exact same room background, clipped ceiling light bloom, shadow falloff, and camera angle from reference photo 1; "
                "update only the speaking mouth aperture, hand action, and foreground prop interaction."
            )

        secondary_clause = (
            f" In the background/adjacent space, preserve the secondary participant naturally: {secondary_person.strip().rstrip('.')}."
            if secondary_person.strip()
            else ""
        )

        p1 = (
            f"{mode_block} A straight-on medium close-up smartphone frame captures a {presenter_age}-year-old everyday {presenter_role} "
            f"({gender_en}) with {bone_txt}. {pron} has realistic low-amplitude skin variation (subtle tonal shifts, mild natural redness around nose and cheeks, "
            "soft natural under-eye shadow, and honest expression lines caused by speech), high local acutance on the closer iris, eyelashes, and hairline, "
            "with zero makeup, zero beauty filter, zero porcelain smoothing, and zero cosmetic enhancements. "
            f"{pron} is captured mid-sentence with lips naturally parted between phonemes and an earnest, attentive expression. "
            f"{pron} resembles an ordinary, anonymous everyday person #{variant_index + 1}, not resembling anyone famous or public figures."
        )

        p2 = (
            f"{pron} is wearing {outfit_txt}. {visual_action.strip().rstrip('.')}. "
            f"ACTIVE PROP HARMONY: {pron} physically holds, scoops, mixes, or applies the props ({props_txt}) with natural finger anatomy — "
            "actively using items on the table with natural two-handed grip. "
            f"{pron} looks directly into the smartphone camera lens, speaking straight to the viewer.{secondary_clause}"
        )

        p3 = (
            f"The background shows {setting_txt}, where an in-frame ceiling light fixture or side window clips naturally under phone autoexposure into a soft white bloom "
            f"while {poss} far cheek and room corners fall off naturally without studio fill light. "
            "Captured at eye level with an ordinary front-facing smartphone camera (24mm equivalent, no Portrait mode) with slight natural framing imbalance and broad depth of field — "
            "cabinets, walls, and everyday objects at 0.5m to 3m remain legible with zero synthetic bokeh. "
            "COLOR PIPELINE: Raw ungraded smartphone footage, straight-out-of-camera neutral white balance and faithful natural skin tone. "
            "No LUT, no cinematic grade, no warm orange/yellow filter, no teal-and-orange look, and no beauty filter. Keep neutral surfaces strictly neutral."
        )

        return (
            "IMPORTANT: THIS IS IPHONE FOOTAGE!! KEEP THE SAME LIGHTING AND QUALITY. No text or UI in the image.\n\n"
            f"{p1}\n\n{p2}\n\n{p3}"
        )

    def compile_veo_ad06_prompt(
        self,
        *,
        scene_index: int,
        total_scenes: int,
        dialogue: str,
        visual_action: str,
        camera_framing: str,
        has_presenter: bool = True,
        presenter_sex: str = "f",
        presenter_age: int = 46,
        presenter_role: str = "registered nurse",
        language: str = "en",
        voice_lock: str = "",
        props: list[str] | None = None,
    ) -> tuple[str, dict[str, Any], str]:
        """Builds the 11-block causal-physics AD06 JSON payload + compact variant."""
        lang_cfg = _LANGUAGE_MAP.get(language, _LANGUAGE_MAP["en"])
        is_cta = scene_index == total_scenes - 1 and total_scenes > 1
        is_male = presenter_sex.lower().startswith("m")
        gender_word = "man" if is_male else "woman"
        poss = "his" if is_male else "her"
        actor_label = (
            "person's hands"
            if not has_presenter
            else f"{presenter_age}-year-old {gender_word} {presenter_role}"
        )
        props_str = ", ".join(props) if props else "the tabletop demonstration props"

        voice_profile = voice_lock or self.build_voice_lock(
            sex=presenter_sex, age=presenter_age, language=language, role=presenter_role
        )

        if is_cta:
            energy_txt = "Very fast, warm, direct closing instruction."
            expr_txt = "Confident, casual, and action-oriented with a slight expectant nod at the end."
        elif scene_index == 1:
            energy_txt = "Fast, clear mechanism and practical demonstration."
            expr_txt = "Earnest, authoritative, and engaged while demonstrating."
        else:
            energy_txt = "Urgent, spontaneous hook captured mid-action."
            expr_txt = "Alert eyes, raised eyebrows, and genuine everyday urgency."

        camera_mode = (
            "FIRST-PERSON OVERHEAD / TABLETOP SMARTPHONE POV"
            if not has_presenter
            else "DIRECT FRONT-FACING SMARTPHONE CAMERA POV"
        )

        payload: dict[str, Any] = {
            "visual_reference": (
                f"Animate the exact {actor_label} from the input image. Preserve exact facial identity, bone structure, "
                f"low-amplitude natural skin, loose hair strands, matte pastel outfit, {props_str}, lived-in background geometry, "
                "clipped ceiling light bloom, and framing with zero object disappearance."
            ),
            "visual_style": {
                "format": "vertical 9:16",
                "look": "raw ungraded smartphone footage, straight-out-of-camera neutral color, authentic live-action UGC",
                "energy": "Fast, raw, spontaneous conversational presence — never polished commercial acting.",
            },
            "camera": {
                "mode": camera_mode,
                "critical_pov_rule": "The viewer looks directly through the invisible recording smartphone; never render an extra phone or rig.",
                "framing": camera_framing,
                "restriction": "Static locked-off smartphone camera: zero zoom, zero cuts, zero transitions, zero artificial push-in.",
            },
            "physical_camera_behavior": {
                "core_rule": (
                    "All body emphasis and prop manipulation follow causal shoulder -> elbow -> wrist -> fingers biomechanics, "
                    "creating proportional shoulder/arm movement, subtle fabric fold response, tiny natural inertia, and a smooth settle."
                ),
                "forbidden": "No robotic head bobbing, no floating hands, no passive finger-pointing, no random shake, no gimbal glide.",
            },
            "performance": {
                "opening": "Begin speaking immediately on frame 1 mid-breath with natural direct eye contact.",
                "energy": energy_txt,
                "eye_contact": "Unbroken natural lens contact." if is_cta else "Strong direct lens contact.",
                "expression": expr_txt,
                "gesture": (
                    f"{visual_action.strip().rstrip('.')}. "
                    "ACTIVE PROP HARMONY: Physically hold, scoop, pour, mix, or apply the props cleanly — never passively point at the table."
                ),
                "skin_physics": "Natural cheek, jaw, and nasolabial skin elasticity synchronized with lip-sync and breathing.",
                "pace_rule": "Facial transitions and hand mechanics tightly synchronized with rapid spoken syllables.",
            },
            "voice_identity": {
                "critical_rule": f"MAINTAIN A SINGLE CONSISTENT {('MALE' if is_male else 'FEMALE')} VOICE IDENTITY THROUGHOUT THE ENTIRE VIDEO.",
                "profile": voice_profile,
                "identity_lock": "Preserve exact vocal age, baseline pitch, timbre, resonance, and accent across every clip.",
            },
            "speech_direction": {
                "language": lang_cfg["speech_lang"],
                "lip_sync": lang_cfg["lip_sync"],
                "pronunciation": lang_cfg["pronunciation"],
                "delivery": "Brisk conversational UGC pace (~185-205 words per minute), clear and 100% intelligible.",
                "rhythm": "Zero dead air at start, brief natural breaths, complete articulation of the final word before the clip ends.",
                "critical_rule": f"Begin speaking immediately on frame 1. {lang_cfg['cta_lock']}",
                "forbidden": "No radio announcer voice, no robotic cadence, no whisper, no slurring.",
            },
            "audio_perspective": {
                "core_rule": f"Natural indoor smartphone microphone perspective (~50cm distance) matching {poss} visible physical distance.",
            },
            "audio": {
                "quality": "Clean, clear foreground vocal track with crisp consonants and natural vowels.",
                "only_audible_element": "SPOKEN HUMAN VOICE IS THE ONLY AUDIBLE ELEMENT.",
                "forbidden": "No background music, no sound effects, no crowd noise, no metallic reverb, no audio clipping.",
            },
            "spoken_audio_lock": (
                "IMPORTANT — SPOKEN AUDIO ONLY:\n"
                "Generate the dialogue exclusively as spoken audio. ABSOLUTELY NO visible text at any moment: "
                "no subtitles, no captions, no burned-in words, no speech bubbles, no UI icons, no watermarks, and no overlays."
            ),
            "dialogue": dialogue,
            "final_visual_restriction": "FINAL VISUAL RESTRICTION: Zero visible text or social media UI from the first frame to the last frame.",
        }

        subject_line = "The hands in the reference image demonstrate while a speaker talks aloud" if not has_presenter else f"The {gender_word} in the reference image speaks aloud"
        header = (
            "RAW UNEDITED SMARTPHONE CAMERA FOOTAGE (STRICTLY ZERO ON-SCREEN TEXT, ZERO SUBTITLES, ZERO CAPTIONS, ZERO SOCIAL MEDIA UI). "
            f"{subject_line} in {lang_cfg['short_name']} (spoken audio only, never written on screen): {dialogue}\n"
        )
        full_json_str = header + json.dumps(payload, ensure_ascii=False, indent=2)

        compact = (
            f"Raw ungraded 9:16 smartphone footage, zero zoom, zero cuts, zero on-screen text or UI. "
            f"Starting immediately on frame 1, {visual_action.strip().rstrip('.')}, speaking clearly in natural {lang_cfg['short_name']} "
            f'with accurate lip-sync: "{dialogue}". Broad 24mm depth of field, natural skin elasticity, spoken voice only, no music.'
        )
        return full_json_str, payload, compact

    def compile_scene(
        self,
        *,
        scene_index: int,
        total_scenes: int,
        role: str,
        dialogue: str,
        visual_action: str,
        camera_framing: str,
        concept: CreativeConcept,
        language: str,
        voice_lock: str,
        variant_index: int = 0,
    ) -> SceneSpec:
        raw_img = self.compile_image_prompt(
            scene_index=scene_index,
            has_presenter=concept.has_presenter,
            presenter_sex=concept.presenter_sex if concept.presenter_sex != "none" else "f",
            presenter_age=concept.presenter_age,
            presenter_role=concept.presenter_role,
            presenter_outfit=concept.presenter_outfit,
            visual_action=visual_action,
            visual_setting=concept.visual_setting,
            props=concept.props,
            secondary_person=concept.secondary_person,
            variant_index=variant_index,
        )

        safe_dlg, safe_act, safe_img, rep = self.sanitizer.sanitize_scene_inputs(
            dialogue=dialogue,
            visual_action=visual_action,
            image_prompt=raw_img,
            cta_mode=concept.cta_mode,
        )

        veo_str, veo_dict, compact = self.compile_veo_ad06_prompt(
            scene_index=scene_index,
            total_scenes=total_scenes,
            dialogue=safe_dlg,
            visual_action=safe_act,
            camera_framing=camera_framing,
            has_presenter=concept.has_presenter,
            presenter_sex=concept.presenter_sex if concept.presenter_sex != "none" else "f",
            presenter_age=concept.presenter_age,
            presenter_role=concept.presenter_role,
            language=language,
            voice_lock=voice_lock,
            props=concept.props,
        )

        words = [w for w in safe_dlg.split() if w.strip()]
        est_dur = round(max(4.5, min(8.0, len(words) / 2.9 + 0.8)), 1)

        return SceneSpec(
            number=scene_index + 1,
            role=role,  # type: ignore[arg-type]
            spoken_dialogue=safe_dlg,
            word_count=len(words),
            visual_action=safe_act,
            camera_framing=camera_framing,
            props_in_use=list(concept.props),
            duration_seconds=est_dur,
            image_prompt=safe_img,
            veo_prompt_json=veo_str,
            veo_prompt_dict=veo_dict,
            veo_compact_prompt=compact,
            sanitize_report=rep,
        )

    def compile_storyboard(
        self,
        concept: CreativeConcept,
        *,
        language: str = "en",
        model: str = DEFAULT_VEO_MODEL,
        pilot_count: int = DEFAULT_PILOT_COUNT,
        allow_paid_model: bool = False,
        custom_scenes: list[dict[str, Any]] | None = None,
        variant_index: int = 0,
    ) -> Storyboard:
        policy = self.sanitizer.enforce_execution_policy(
            requested_model=model,
            requested_count=pilot_count,
            allow_paid_model=allow_paid_model,
            pilot_approved=False,
        )
        safe_model = policy["model"]

        sex_for_voice = concept.presenter_sex if concept.presenter_sex != "none" else "f"
        voice_lock = self.build_voice_lock(
            sex=sex_for_voice,
            age=concept.presenter_age,
            language=language,
            role=concept.presenter_role,
        )

        source_scenes = custom_scenes if custom_scenes else concept.scene_drafts
        total_scenes = len(source_scenes)
        compiled_scenes: list[SceneSpec] = []
        all_findings: list[dict[str, Any]] = []

        for idx, sc in enumerate(source_scenes):
            role = sc.get("role") or ("hook" if idx == 0 else ("cta" if idx == total_scenes - 1 else "mechanism"))
            framing = sc.get("camera_framing") or (
                "Close-medium vertical 9:16 kitchen counter smartphone framing (24mm equivalent), presenter slightly off-center with foreground props visible."
            )
            spec = self.compile_scene(
                scene_index=idx,
                total_scenes=total_scenes,
                role=str(role),
                dialogue=str(sc.get("spoken_dialogue") or sc.get("dialogue") or ""),
                visual_action=str(sc.get("visual_action") or sc.get("action") or ""),
                camera_framing=str(framing),
                concept=concept,
                language=language,
                voice_lock=voice_lock,
                variant_index=variant_index,
            )
            compiled_scenes.append(spec)
            for f in spec.sanitize_report.findings:
                all_findings.append(
                    {
                        "scene": spec.number,
                        "category": f.category,
                        "severity": f.severity,
                        "field": f.field,
                        "matched": f.matched,
                        "replacement": f.replacement,
                        "reason": f.reason,
                    }
                )

        safety_summary = {
            "passed": all(s.sanitize_report.passed for s in compiled_scenes),
            "total_findings": len(all_findings),
            "rewritten_count": sum(1 for f in all_findings if f["severity"] == "rewritten"),
            "warning_count": sum(1 for f in all_findings if f["severity"] == "warning"),
            "blocked_count": sum(1 for f in all_findings if f["severity"] == "blocked"),
            "findings": all_findings,
            "model_locked": safe_model,
            "model_policy_warnings": policy["warnings"],
            "pilot_first_count": min(DEFAULT_PILOT_COUNT, int(pilot_count)),
        }

        return Storyboard(
            concept_id=concept.id,
            title=concept.title,
            product_name=str(source_scenes[0].get("product_name", "")) if source_scenes else "",
            niche="wellness",
            language=language,  # type: ignore[arg-type]
            cta_mode=concept.cta_mode,
            cta_keyword=concept.cta_keyword,
            has_presenter=concept.has_presenter,
            presenter_sex=concept.presenter_sex,
            presenter_age=concept.presenter_age,
            presenter_role=concept.presenter_role,
            presenter_outfit=concept.presenter_outfit,
            visual_setting=concept.visual_setting,
            model=safe_model,
            pilot_count=min(DEFAULT_PILOT_COUNT, int(pilot_count)),
            voice_identity_lock=voice_lock,
            scenes=compiled_scenes,
            safety_summary=safety_summary,
        )

    def compile_puzzle_board(
        self,
        request: PuzzleBoardCompileRequest,
    ) -> tuple[Storyboard, FormatRecipe, dict[str, Any]]:
        """
        Compiles a user-assembled Puzzle Board directly into a Storyboard + FormatRecipe.
        When `request.preserve_exact_copy` is True, each scene's `speech` is preserved
        100% verbatim while SafetySanitizer returns non-destructive advisory warnings.
        """
        policy = self.sanitizer.enforce_execution_policy(
            requested_model=request.model,
            requested_count=request.pilot_count,
            allow_paid_model=request.allow_paid_model,
            pilot_approved=False,
        )
        safe_model = policy["model"]

        preset_settings = {
            "kitchen_pastel": _KITCHEN_SETTINGS[0],
            "clinical_wellness": _KITCHEN_SETTINGS[2],
            "living_room": _KITCHEN_SETTINGS[1],
            "pov_tabletop": "an ordinary marble home kitchen countertop with everyday dishes and soft window daylight",
        }

        first_persona = request.scenes[0].persona
        has_presenter = first_persona != "pov_no_presenter"
        sex = "m" if first_persona == "male_specialist" else ("none" if not has_presenter else "f")
        role = "wellness specialist" if sex == "m" else ("hands-only creator" if not has_presenter else "registered nurse")
        age = 46

        voice_lock = self.build_voice_lock(
            sex=sex if sex != "none" else "f",
            age=age,
            language=request.language,
            role=role,
        )

        compiled_scenes: list[SceneSpec] = []
        advisory_warnings: list[dict[str, Any]] = []
        total_scenes = len(request.scenes)

        for idx, piece in enumerate(request.scenes):
            piece_has_presenter = piece.persona != "pov_no_presenter"
            piece_sex = "m" if piece.persona == "male_specialist" else ("none" if not piece_has_presenter else "f")
            piece_role = (
                piece.persona_description.strip()
                if (piece.persona == "custom" and piece.persona_description.strip())
                else ("wellness specialist" if piece_sex == "m" else ("hands-only creator" if not piece_has_presenter else "registered nurse"))
            )
            setting_txt = (
                piece.visual_setting.strip()
                or preset_settings.get(piece.visual_preset, _KITCHEN_SETTINGS[idx % len(_KITCHEN_SETTINGS)])
            )
            action_txt = (
                piece.action.strip()
                or piece.visual_description.strip()
                or "Actively holds and demonstrates the everyday props on the counter while speaking directly to camera."
            )
            framing_txt = (
                piece.camera_framing.strip()
                or (
                    "Overhead/chest-level 24mm smartphone tabletop framing, static locked camera, broad depth of field."
                    if not piece_has_presenter
                    else "Front-facing 24mm smartphone kitchen counter framing, slightly off-center candid crop, broad depth of field."
                )
            )

            raw_img = self.compile_image_prompt(
                scene_index=idx,
                has_presenter=piece_has_presenter,
                presenter_sex=piece_sex if piece_sex != "none" else "f",
                presenter_age=age,
                presenter_role=piece_role,
                visual_action=action_txt,
                visual_setting=setting_txt,
                props=piece.props or None,
                variant_index=idx,
            )

            # Non-destructive check on user's exact speech
            rep_speech = self.sanitizer.sanitize_text(piece.speech, field="speech", is_audio=True)
            rep_act = self.sanitizer.sanitize_text(action_txt, field="action", is_audio=False)
            rep_img = self.sanitizer.sanitize_text(raw_img, field="image_prompt", is_audio=False)

            final_speech = piece.speech.strip() if request.preserve_exact_copy else rep_speech.sanitized_text
            final_action = action_txt if request.preserve_exact_copy else rep_act.sanitized_text
            final_img = self.sanitizer.ensure_anonymous_lock(rep_img.sanitized_text)

            veo_str, veo_dict, compact = self.compile_veo_ad06_prompt(
                scene_index=idx,
                total_scenes=total_scenes,
                dialogue=final_speech,
                visual_action=final_action,
                camera_framing=framing_txt,
                has_presenter=piece_has_presenter,
                presenter_sex=piece_sex if piece_sex != "none" else "f",
                presenter_age=age,
                presenter_role=piece_role,
                language=request.language,
                voice_lock=voice_lock,
                props=piece.props or None,
            )

            words = [w for w in final_speech.split() if w.strip()]
            est_dur = round(max(2.0, len(words) / 2.75 + 0.6), 1)
            combined_findings = rep_speech.findings + rep_act.findings + rep_img.findings

            for f in combined_findings:
                advisory_warnings.append(
                    {
                        "scene": idx + 1,
                        "category": f.category,
                        "severity": f.severity,
                        "field": f.field,
                        "matched": f.matched,
                        "suggested_replacement": f.replacement,
                        "reason": f.reason,
                    }
                )

            combined_rep = SanitizeReport(
                passed=all(r.passed for r in (rep_speech, rep_act, rep_img)),
                modified=any((rep_speech.modified, rep_act.modified, rep_img.modified)),
                risk_level="medium" if combined_findings else "low",
                findings=combined_findings,
                original_text=piece.speech,
                sanitized_text=rep_speech.sanitized_text,
            )

            compiled_scenes.append(
                SceneSpec(
                    number=idx + 1,
                    role=piece.role,
                    spoken_dialogue=final_speech,
                    word_count=len(words),
                    visual_action=final_action,
                    camera_framing=framing_txt,
                    props_in_use=list(piece.props),
                    duration_seconds=est_dur,
                    image_prompt=final_img,
                    veo_prompt_json=veo_str,
                    veo_prompt_dict=veo_dict,
                    veo_compact_prompt=compact,
                    sanitize_report=combined_rep,
                )
            )

        safety_summary = {
            "passed": all(s.sanitize_report.passed for s in compiled_scenes),
            "preserve_exact_copy": request.preserve_exact_copy,
            "total_findings": len(advisory_warnings),
            "warning_count": len(advisory_warnings),
            "findings": advisory_warnings,
            "model_locked": safe_model,
            "model_policy_warnings": policy["warnings"],
        }

        sb = Storyboard(
            concept_id="puzzle_board",
            title=request.format_name,
            product_name=request.product_name,
            niche=request.niche,
            language=request.language,
            cta_mode=request.cta_mode,
            cta_keyword=request.cta_word.lower(),
            has_presenter=has_presenter,
            presenter_sex=sex,  # type: ignore[arg-type]
            presenter_age=age,
            presenter_role=role,
            visual_setting=request.scenes[0].visual_setting or _KITCHEN_SETTINGS[0],
            model=safe_model,
            pilot_count=min(DEFAULT_PILOT_COUNT, int(request.pilot_count)),
            voice_identity_lock=voice_lock,
            scenes=compiled_scenes,
            safety_summary=safety_summary,
        )

        slug = re.sub(r"[^a-zA-Z0-9]+", "_", request.format_name).strip("_").upper()[:28] or "PUZZLE"
        recipe_scenes: list[dict[str, Any]] = []
        for idx, (s, piece) in enumerate(zip(compiled_scenes, request.scenes)):
            is_cta = s.role == "cta" or (idx == len(compiled_scenes) - 1 and len(compiled_scenes) > 1)
            sec_slot_dict = None
            if piece.secondary_slot is not None and piece.layout != "fullscreen":
                sec = piece.secondary_slot
                sec_img_p = sec.image_prompt.strip()
                sec_vid_p = sec.video_prompt.strip()
                if sec.source_type == "generated" and not sec_img_p:
                    sec_img_p = self.compile_image_prompt(
                        scene_index=idx,
                        has_presenter=(sec.persona != "pov_no_presenter"),
                        presenter_sex=("m" if sec.persona == "male_specialist" else "f"),
                        visual_action=sec.action or "Actively demonstrating product props",
                        visual_setting=sec.visual_description,
                        variant_index=idx + 1,
                    )
                if sec.source_type == "generated" and not sec_vid_p:
                    sec_vid_p, _, _ = self.compile_veo_ad06_prompt(
                        scene_index=idx,
                        total_scenes=len(compiled_scenes),
                        dialogue=sec.speech or s.spoken_dialogue,
                        visual_action=sec.action or "Demonstrating calmly",
                        camera_framing="24mm smartphone counter framing",
                        has_presenter=(sec.persona != "pov_no_presenter"),
                        presenter_sex=("m" if sec.persona == "male_specialist" else "f"),
                        language=request.language,
                        voice_lock=voice_lock,
                    )
                sec_slot_dict = {
                    "source_type": sec.source_type,
                    "media_path": sec.media_path,
                    "trim_start": float(sec.trim_start),
                    "duration_s": float(sec.duration_s),
                    "image_prompt": sec_img_p,
                    "video_prompt": sec_vid_p,
                    "speech": sec.speech,
                }

            recipe_scenes.append(
                {
                    "index": idx,
                    "number": s.number,
                    "role": s.role,
                    "dialogue": s.spoken_dialogue,
                    "speech": s.spoken_dialogue,
                    "word_count": s.word_count,
                    "duration_seconds": s.duration_seconds,
                    "action": s.visual_action,
                    "camera_framing": s.camera_framing,
                    "props_in_use": s.props_in_use,
                    "source_viral_id": piece.source_viral_id,
                    "source_label": piece.source_label,
                    "image_prompt": s.image_prompt,
                    "video_prompt": s.veo_prompt_json,
                    "veo_prompt_json": s.veo_prompt_json,
                    "veo_compact_prompt": s.veo_compact_prompt,
                    "is_cta": is_cta,
                    "is_zero_face": piece.persona == "pov_no_presenter",
                    "aspect_video": 1,
                    "aspect_image": 2,
                    "layout": piece.layout,
                    "primary_source_type": piece.primary_source_type,
                    "primary_media_path": piece.primary_media_path,
                    "primary_trim_start": float(piece.primary_trim_start),
                    "primary_duration_s": float(piece.primary_duration_s),
                    "audio_source": piece.audio_source,
                    "pip_position": piece.pip_position,
                    "secondary_slot": sec_slot_dict,
                    "sanitize_passed": s.sanitize_report.passed,
                }
            )

        recipe = FormatRecipe(
            format_id=f"FMT_{slug}",
            name=request.format_name,
            description=f"Puzzle Board mix ({len(recipe_scenes)} scenes) for {request.product_name}",
            product_name=request.product_name,
            niche=request.niche,
            language=request.language,
            model=safe_model,
            pilot_first=True,
            pilot_count=min(DEFAULT_PILOT_COUNT, int(request.pilot_count)),
            cta_mode=request.cta_mode,
            cta_keyword=request.cta_word.lower(),
            presenter_policy={
                "has_presenter": has_presenter,
                "sex": sex,
                "age": age,
                "role": role,
                "unique_per_video": True,
            },
            voice_lock=voice_lock,
            scenes=recipe_scenes,
            safety_checked=True,
            safety_findings_count=len(advisory_warnings),
            preserve_exact_copy=request.preserve_exact_copy,
            metadata={
                "source": "puzzle_board",
                "preserve_exact_copy": request.preserve_exact_copy,
                "source_virals": [p.source_viral_id for p in request.scenes if p.source_viral_id],
            },
        )

        timing_alerts = [
            {
                "scene": s.number,
                "word_count": s.word_count,
                "estimated_seconds": s.duration_seconds,
                "over_8s_warning": s.word_count > 24 or s.duration_seconds > 7.5,
            }
            for s in compiled_scenes
        ]
        return sb, recipe, {"advisory_warnings": advisory_warnings, "timing_alerts": timing_alerts}
