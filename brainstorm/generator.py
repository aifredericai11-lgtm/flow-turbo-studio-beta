"""
Concept Generator & Brainstorming Engine for Flow Studio Kit.

Converts a raw user idea (or optional viral reference) into:
1. 3-5 distinct CreativeConcept hook angles
2. Compiled 3-scene Storyboards with pre-flight safety sanitization
3. Reusable FormatRecipe JSON packages ready for BatchRunner
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Callable

from .compiler import PromptCompiler, _KITCHEN_SETTINGS, _PASTEL_OUTFITS_F, _PASTEL_OUTFITS_M
from .models import (
    DEFAULT_PILOT_COUNT,
    DEFAULT_VEO_MODEL,
    BrainstormRequest,
    CreativeConcept,
    FormatRecipe,
    Storyboard,
)
from .sanitizer import SafetySanitizer


def default_recipes_dir() -> Path:
    env_dir = os.environ.get("FLOW_STUDIO_RECIPES_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    data_dir = os.environ.get("FLOW_STUDIO_DATA_DIR", "").strip()
    if data_dir:
        return Path(data_dir) / "recipes"
    return Path.cwd() / "recipes"


_CTA_TEMPLATES: dict[str, dict[str, str]] = {
    "en": {
        "dm_keyword": "Save this video, comment {kw} below, and follow so I can send you the exact morning steps.",
        "first_comment": "Save this video and check the very first comment right below for the full step-by-step recipe.",
    },
    "pt": {
        "dm_keyword": "Salva esse vídeo, comenta {kw} aqui embaixo e me segue para eu te enviar o passo a passo completo.",
        "first_comment": "Salva esse vídeo e confere o primeiro comentário fixado logo abaixo com a receita completa.",
    },
    "es": {
        "dm_keyword": "Guarda este video, comenta {kw} aquí abajo y sígueme para enviarte la guía paso a paso.",
        "first_comment": "Guarda este video y revisa el primer comentario justo abajo para ver la receta completa.",
    },
    "de": {
        "dm_keyword": "Speichere dieses Video und kommentiere unten mit {kw}, dann schicke ich dir das komplette Rezept.",
        "first_comment": "Speichere dieses Video und den Link zum kompletten Rezept findest du direkt im ersten Kommentar.",
    },
    "fr": {
        "dm_keyword": "Enregistre cette vidéo, commente {kw} ci-dessous et abonne-toi pour recevoir la méthode complète.",
        "first_comment": "Enregistre cette vidéo et retrouve le lien complet directement dans le premier commentaire ci-dessous.",
    },
}


class ConceptGenerator:
    """Generates 3-5 diverse creative hook angles from a raw idea or viral reference."""

    def __init__(self, sanitizer: SafetySanitizer | None = None, llm_fn: Callable[[str], str] | None = None) -> None:
        self.sanitizer = sanitizer or SafetySanitizer()
        self.llm_fn = llm_fn

    def _extract_topic_core(self, request: BrainstormRequest) -> str:
        idea = re.sub(r"\s+", " ", request.idea).strip()
        words = idea.split()
        if len(words) > 6:
            idea = " ".join(words[:6])
        if len(idea) > 48:
            idea = idea[:48].rsplit(" ", 1)[0]
        return idea.rstrip(".,;:!?")

    def _resolve_presenter(self, request: BrainstormRequest) -> tuple[bool, str, str, int]:
        ref = request.reference
        if request.presenter_mode == "pov_no_presenter" or (ref is not None and not ref.has_presenter):
            return False, "none", "hands-only creator", request.presenter_age

        if request.presenter_mode == "male_specialist":
            return True, "m", "senior wellness specialist", request.presenter_age
        if request.presenter_mode == "female_nurse":
            return True, "f", "registered nurse", request.presenter_age

        if ref is not None and ref.presenter_sex in ("f", "m"):
            role = "registered nurse" if ref.presenter_sex == "f" else "wellness specialist"
            return True, ref.presenter_sex, role, request.presenter_age

        return True, "f", "registered nurse", request.presenter_age

    def _build_cta_line(self, request: BrainstormRequest) -> str:
        lang = request.language if request.language in _CTA_TEMPLATES else "en"
        kw = (request.cta_keyword or "yes").strip().lower()
        tpl = _CTA_TEMPLATES[lang][request.cta_mode]
        return tpl.format(kw=kw)

    def _build_scene_scripts(
        self,
        *,
        angle_key: str,
        request: BrainstormRequest,
        has_presenter: bool,
        props: list[str],
    ) -> list[dict[str, str]]:
        lang = request.language
        topic = self._extract_topic_core(request)
        product = request.product_name.strip() or "this daily ritual"
        cta_line = self._build_cta_line(request)
        p_main = props[0] if props else "ceramic bowl and spoon"
        p_sec = props[1] if len(props) > 1 else "clear water glass"

        if request.reference and request.reference.scenes and angle_key == "viral_clone_1to1":
            drafts: list[dict[str, str]] = []
            for idx, ref_sc in enumerate(request.reference.scenes[: request.num_scenes]):
                is_last = idx == min(len(request.reference.scenes), request.num_scenes) - 1
                dlg = str(ref_sc.get("dialogue") or ref_sc.get("spoken_dialogue") or "").strip()
                act = str(ref_sc.get("action") or ref_sc.get("visual_action") or "").strip()
                if is_last or not dlg:
                    dlg = cta_line if is_last else f"Here is how {topic} actually works using {p_main} in thirty seconds."
                if not act:
                    act = f"Actively holds and mixes {p_main} with {p_sec} while speaking directly to camera."
                drafts.append(
                    {
                        "role": "hook" if idx == 0 else ("cta" if is_last else "mechanism"),
                        "spoken_dialogue": dlg,
                        "visual_action": act,
                        "camera_framing": request.reference.camera_framing
                        or "Front-facing 24mm smartphone counter framing, broad depth of field, zero zoom.",
                    }
                )
            return drafts

        if lang == "pt":
            scripts_by_angle = {
                "kitchen_ritual": [
                    (
                        f"Se você ainda ignora esse detalhe de {topic}, olha o que acontece quando você prepara isso em casa toda manhã.",
                        f"Segurando e misturando ativamente {p_main} e {p_sec} na bancada enquanto fala direto para a lente.",
                    ),
                    (
                        f"Em vez de complicar, {product} funciona porque combina ritmo natural com absorção simples antes da primeira refeição.",
                        f"Levanta a colher com {p_main} próximo à câmera mantendo contato visual firme e gesto natural com o ombro e punho.",
                    ),
                    (
                        cta_line,
                        f"Apoia {p_main} na bancada mantendo o {p_sec} na mão esquerda e finaliza olhando firme na lente.",
                    ),
                ],
                "pattern_interrupt": [
                    (
                        f"Para tudo antes de gastar mais dinheiro sem entender por que {topic} trava sua rotina logo cedo.",
                        f"Inicia no meio da ação segurando {p_main} em movimento real sobre a bancada da cozinha.",
                    ),
                    (
                        f"O ponto central não é força de vontade, e sim destravar o sinal natural com esse preparo simples de {product}.",
                        f"Despeja e mistura suavemente dentro de {p_sec} mantendo todos os objetos visíveis na bancada.",
                    ),
                    (
                        cta_line,
                        "Mantém o utensílio em mãos e inclina levemente o tronco para frente com expressão confiante.",
                    ),
                ],
                "hands_on_demo": [
                    (
                        f"Olha de perto o que acontece em segundos quando você junta esses dois ingredientes simples para {topic}.",
                        f"Mãos em foco demonstrando ativamente {p_main} sobre {p_sec} em luz natural de cozinha.",
                    ),
                    (
                        f"É exatamente essa reação limpa que torna {product} tão prático para quem já cansou de promessas vazias.",
                        f"Continua mexendo {p_main} com movimentos causais reais mostrando a textura sem cortes.",
                    ),
                    (
                        cta_line,
                        "Finaliza segurando o recipiente estável próximo ao centro do quadro com ritmo direto.",
                    ),
                ],
                "myth_buster": [
                    (
                        f"Todo mundo repete o mesmo erro sobre {topic}, mas ninguém te mostra esse ajuste simples de cozinha.",
                        f"Abre o pote e prepara {p_main} diretamente diante da câmera com expressão atenta.",
                    ),
                    (
                        f"Quando você aplica a lógica prática de {product}, o corpo responde sem exageros e sem rotina complicada.",
                        f"Combina os ingredientes em {p_sec} mantendo a embalagem visível na bancada.",
                    ),
                    (
                        cta_line,
                        "Fecha a mistura e faz um aceno natural firme encerrando a fala sem pressa.",
                    ),
                ],
            }
        else:
            scripts_by_angle = {
                "kitchen_ritual": [
                    (
                        f"Before you try another complicated routine for {topic}, look at what this simple morning kitchen habit actually does.",
                        f"Actively scooping and mixing {p_main} beside {p_sec} on the stone counter while speaking mid-motion to the lens.",
                    ),
                    (
                        f"Instead of harsh stimulants, {product} supports steady natural balance right at the start of your day. Every person I guide tries this first.",
                        f"Holds {p_main} steadily in one hand while stirring gently with the other, maintaining direct lens contact.",
                    ),
                    (
                        cta_line,
                        f"Sets the spoon cleanly beside {p_sec} and leans slightly closer with warm, confident eye contact.",
                    ),
                ],
                "pattern_interrupt": [
                    (
                        f"Stop scrolling if you are tired of guessing about {topic} because most people miss this thirty-second counter step.",
                        f"Captured mid-sentence holding {p_main} up clearly at chest height while preparing {p_sec}.",
                    ),
                    (
                        f"The real shift happens when you pair everyday kitchen timing with the gentle mechanism behind {product} before breakfast.",
                        f"Pours and blends ingredients naturally inside {p_sec}, keeping every counter prop visible and steady.",
                    ),
                    (
                        cta_line,
                        "Holds the prepared glass naturally at chest level with calm, confident eye contact.",
                    ),
                ],
                "hands_on_demo": [
                    (
                        f"Watch closely what happens in five seconds when you combine these two ordinary pantry items for {topic}.",
                        f"Actively pouring and swirling {p_main} into {p_sec} so the physical reaction is clearly visible in frame.",
                    ),
                    (
                        f"That simple natural reaction is why {product} feels effortless compared to expensive routines nobody sticks with.",
                        f"Continues stirring smoothly with causal wrist-to-hand motion while explaining clearly to camera.",
                    ),
                    (
                        cta_line,
                        "Rests the glass gently on the counter edge while keeping steady direct eye contact.",
                    ),
                ],
                "myth_buster": [
                    (
                        f"Most advice about {topic} gets the sequence completely backwards, and this simple kitchen check proves why.",
                        f"Measures out {p_main} carefully with a metal spoon over {p_sec} in a lived-in kitchen.",
                    ),
                    (
                        f"Once you focus on consistent daily absorption with {product}, you stop fighting your schedule every single afternoon.",
                        f"Demonstrates the exact measurement ratio using {p_main} and {p_sec} without hiding any prop.",
                    ),
                    (
                        cta_line,
                        "Gives a warm confident nod while resting one hand lightly around the glass on the counter.",
                    ),
                ],
            }

        chosen = scripts_by_angle.get(angle_key, scripts_by_angle["kitchen_ritual"])
        if not has_presenter:
            chosen = [
                (dlg, f"Hands-only tabletop shot: {act}")
                for (dlg, act) in chosen
            ]

        roles = ["hook", "mechanism", "cta"]
        return [
            {
                "role": roles[i] if i < 3 else "continuation",
                "spoken_dialogue": chosen[i % len(chosen)][0],
                "visual_action": chosen[i % len(chosen)][1],
                "camera_framing": (
                    "Overhead/chest-level 24mm smartphone tabletop framing, static locked camera, broad depth of field."
                    if not has_presenter
                    else "Front-facing 24mm smartphone kitchen counter framing, slightly off-center candid crop, broad depth of field."
                ),
            }
            for i in range(request.num_scenes)
        ]

    def generate_concepts(self, request: BrainstormRequest) -> list[CreativeConcept]:
        has_presenter, sex, role, age = self._resolve_presenter(request)
        cta_text = self._build_cta_line(request)
        kw = (request.cta_keyword or "yes").strip().lower()
        topic = self._extract_topic_core(request)

        base_props = (
            list(request.reference.props)
            if (request.reference and request.reference.props)
            else ["small white ceramic bowl with metal spoon", "clear water glass", "classic orange baking soda carton"]
        )
        secondary = request.reference.secondary_person if request.reference else ""

        outfit_pool = _PASTEL_OUTFITS_M if sex == "m" else _PASTEL_OUTFITS_F

        angle_blueprints: list[dict[str, str]] = [
            {
                "key": "viral_clone_1to1" if request.reference else "kitchen_ritual",
                "title": "1:1 Reference Clone (Fresh Presenter & Room)" if request.reference else "Morning Kitchen Ritual Hook",
                "hook_type": "viral_structure_clone" if request.reference else "kitchen_ritual",
                "hook_angle": (
                    f"Preserves the exact validated viral gesture ({request.reference.gesture or 'countertop demo'}) while swapping to an unseen presenter & pastel home kitchen."
                    if request.reference
                    else f"Opens mid-action on a practical morning kitchen counter ritual addressing {topic}."
                ),
                "mechanism": f"Explains how {request.product_name} works through a simple repeatable morning sequence.",
                "emotion": "curiosity",
            },
            {
                "key": "pattern_interrupt",
                "title": "Urgent Pattern-Interrupt Counter Hook",
                "hook_type": "pattern_interrupt",
                "hook_angle": f"Direct 'stop scrolling' counter demonstration challenging common mistakes around {topic}.",
                "mechanism": f"Reframes {request.product_name} around timing and natural absorption instead of willpower.",
                "emotion": "urgency",
            },
            {
                "key": "hands_on_demo",
                "title": "5-Second Tactile Reaction Demo",
                "hook_type": "tactile_demo",
                "hook_angle": f"Immediate close physical demonstration mixing pantry props to trigger visual curiosity around {topic}.",
                "mechanism": f"Connects the visible tactile reaction directly to the gentle everyday benefit of {request.product_name}.",
                "emotion": "fascination",
            },
            {
                "key": "myth_buster",
                "title": "Myth-Buster Sequence Correction",
                "hook_type": "myth_buster",
                "hook_angle": f"Calls out why standard advice on {topic} gets the order backwards and demonstrates the simple fix.",
                "mechanism": f"Positions {request.product_name} as the structured, zero-stress daily anchor.",
                "emotion": "relief",
            },
            {
                "key": "kitchen_ritual",
                "title": "Quiet Evening Reset Perspective",
                "hook_type": "evening_reset",
                "hook_angle": f"Calm end-of-day counter check-in showing a realistic 30-second wind-down prep for {topic}.",
                "mechanism": f"Highlights consistency and next-morning readiness with {request.product_name}.",
                "emotion": "trust",
            },
        ]

        concepts: list[CreativeConcept] = []
        for idx, bp in enumerate(angle_blueprints[: request.num_angles]):
            setting = _KITCHEN_SETTINGS[idx % len(_KITCHEN_SETTINGS)]
            outfit = "" if not has_presenter else outfit_pool[idx % len(outfit_pool)]
            drafts = self._build_scene_scripts(
                angle_key=bp["key"],
                request=request,
                has_presenter=has_presenter,
                props=base_props,
            )
            # Pre-sanitize drafts cleanly
            for d in drafts:
                s_dlg, s_act, _, _ = self.sanitizer.sanitize_scene_inputs(
                    dialogue=d["spoken_dialogue"],
                    visual_action=d["visual_action"],
                    cta_mode=request.cta_mode,
                )
                d["spoken_dialogue"] = s_dlg
                d["visual_action"] = s_act

            concepts.append(
                CreativeConcept(
                    title=bp["title"],
                    hook_type=bp["hook_type"],
                    hook_angle=bp["hook_angle"],
                    visual_setting=setting,
                    mechanism=bp["mechanism"],
                    cta_text=cta_text,
                    cta_mode=request.cta_mode,
                    cta_keyword=kw,
                    target_emotion=bp["emotion"],
                    props=list(base_props),
                    has_presenter=has_presenter,
                    presenter_sex=sex,  # type: ignore[arg-type]
                    presenter_age=age,
                    presenter_role=role,
                    presenter_outfit=outfit,
                    secondary_person=secondary,
                    estimated_duration_s=round(request.num_scenes * 6.0, 1),
                    scene_drafts=drafts,
                )
            )
        return concepts


class BrainstormEngine:
    """
    End-to-end orchestrator for the Brainstorming Room:
    Idea -> Angles -> Compiled Storyboard (Sanitized) -> FormatRecipe JSON.
    """

    def __init__(
        self,
        *,
        sanitizer: SafetySanitizer | None = None,
        compiler: PromptCompiler | None = None,
        generator: ConceptGenerator | None = None,
        recipes_dir: Path | None = None,
    ) -> None:
        self.sanitizer = sanitizer or SafetySanitizer()
        self.compiler = compiler or PromptCompiler(self.sanitizer)
        self.generator = generator or ConceptGenerator(self.sanitizer)
        self.recipes_dir = recipes_dir or default_recipes_dir()

    def brainstorm(self, request: BrainstormRequest) -> dict[str, Any]:
        concepts = self.generator.generate_concepts(request)
        default_storyboard = self.compile_concept(concepts[0], request=request)
        return {
            "concepts": [c.model_dump() for c in concepts],
            "selected_concept_id": concepts[0].id,
            "storyboard": default_storyboard.model_dump(),
        }

    def compile_concept(
        self,
        concept: CreativeConcept,
        *,
        request: BrainstormRequest | None = None,
        custom_scenes: list[dict[str, Any]] | None = None,
        variant_index: int = 0,
    ) -> Storyboard:
        lang = request.language if request else "en"
        model = request.model if request else DEFAULT_VEO_MODEL
        pilot_count = request.pilot_count if request else DEFAULT_PILOT_COUNT
        allow_paid = request.allow_paid_model if request else False

        sb = self.compiler.compile_storyboard(
            concept,
            language=lang,
            model=model,
            pilot_count=pilot_count,
            allow_paid_model=allow_paid,
            custom_scenes=custom_scenes,
            variant_index=variant_index,
        )
        if request:
            sb.product_name = request.product_name
            sb.niche = request.niche
        return sb

    def export_recipe(
        self,
        storyboard: Storyboard,
        *,
        batch_scale_default: int = 20,
        caption_mode: str = "cta_only",
    ) -> FormatRecipe:
        safe_scenes: list[dict[str, Any]] = []
        for idx, s in enumerate(storyboard.scenes):
            is_cta = s.role == "cta" or (idx == len(storyboard.scenes) - 1 and len(storyboard.scenes) > 1)
            safe_scenes.append(
                {
                    "index": idx,
                    "number": s.number,
                    "role": s.role,
                    "dialogue": s.spoken_dialogue,
                    "speech": s.spoken_dialogue,
                    "word_count": s.word_count,
                    "action": s.visual_action,
                    "camera_framing": s.camera_framing,
                    "props_in_use": s.props_in_use,
                    "duration_seconds": s.duration_seconds,
                    "image_prompt": s.image_prompt,
                    "video_prompt": s.veo_prompt_json,
                    "veo_prompt_json": s.veo_prompt_json,
                    "veo_compact_prompt": s.veo_compact_prompt,
                    "is_cta": is_cta,
                    "is_zero_face": not storyboard.has_presenter,
                    "aspect_video": 1,
                    "aspect_image": 2,
                    "sanitize_passed": s.sanitize_report.passed,
                }
            )

        slug = re.sub(r"[^a-zA-Z0-9]+", "_", storyboard.title).strip("_").upper()[:28] or "CUSTOM"
        return FormatRecipe(
            format_id=f"FMT_{slug}",
            name=storyboard.title,
            description=f"Compiled from Brainstorming Room for {storyboard.product_name or storyboard.niche}",
            product_name=storyboard.product_name or "Custom Product",
            niche=storyboard.niche,
            language=storyboard.language,
            model=DEFAULT_VEO_MODEL if storyboard.model != DEFAULT_VEO_MODEL else storyboard.model,
            pilot_first=True,
            pilot_count=DEFAULT_PILOT_COUNT,
            batch_scale_default=max(DEFAULT_PILOT_COUNT, int(batch_scale_default)),
            caption_mode=caption_mode,  # type: ignore[arg-type]
            cta_mode=storyboard.cta_mode,
            cta_keyword=storyboard.cta_keyword,
            presenter_policy={
                "has_presenter": storyboard.has_presenter,
                "sex": storyboard.presenter_sex,
                "age": storyboard.presenter_age,
                "role": storyboard.presenter_role,
                "outfit": storyboard.presenter_outfit,
                "visual_setting": storyboard.visual_setting,
                "unique_per_video": True,
            },
            voice_lock=storyboard.voice_identity_lock,
            scenes=safe_scenes,
            safety_checked=bool(storyboard.safety_summary.get("passed", True)),
            safety_findings_count=int(storyboard.safety_summary.get("total_findings", 0)),
            metadata={
                "source": "brainstorm_room",
                "storyboard_id": storyboard.id,
                "concept_id": storyboard.concept_id,
            },
        )

    def save_recipe(self, recipe: FormatRecipe) -> Path:
        self.recipes_dir.mkdir(parents=True, exist_ok=True)
        safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", recipe.format_id).strip("_") or "recipe"
        out_path = self.recipes_dir / f"{safe_name}.json"
        out_path.write_text(recipe.model_dump_json(indent=2), encoding="utf-8")
        return out_path

    def list_recipes(self) -> list[dict[str, Any]]:
        if not self.recipes_dir.exists():
            return []
        items: list[dict[str, Any]] = []
        for p in sorted(self.recipes_dir.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                data["_file_path"] = str(p)
                items.append(data)
            except Exception:
                continue
        return items

    def load_recipe(self, format_id_or_path: str) -> FormatRecipe:
        cand = Path(format_id_or_path)
        if not cand.exists():
            safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", format_id_or_path).strip("_")
            cand = self.recipes_dir / f"{safe_name}.json"
        data = json.loads(cand.read_text(encoding="utf-8"))
        return FormatRecipe(**data)
