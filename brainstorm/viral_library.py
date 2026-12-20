"""
Portable Viral Catalog Library for the Brainstorming Puzzle Board.

Reads `virals_catalog.json` from `config.data_dir` (with clean built-in demo entries
when the file is absent on a fresh clone) and supports optional syncing/MP4 import
via `adapters.viral_catalog_sync` without any hardcoded paths.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import ViralCatalogItem, ViralSceneItem


def resolve_data_dir(data_dir: Path | None = None) -> Path:
    if data_dir is not None:
        return Path(data_dir)
    for env_key in ("FLOW_DATA_DIR", "FLOW_STUDIO_DATA_DIR"):
        val = os.environ.get(env_key, "").strip()
        if val:
            return Path(val).expanduser().resolve()
    try:
        from flow_engine.config import FlowStudioConfig  # type: ignore

        return FlowStudioConfig.from_env().data_dir
    except Exception:
        return Path.cwd() / "data"


_DEMO_VIRALS: list[dict[str, Any]] = [
    {
        "viral_id": "DEMO_EN_KITCHEN_01",
        "format_code": "DEMO_F01",
        "title": "Warm Lemon & Baking Soda Countertop Hook",
        "language": "en",
        "niche": "wellness",
        "sales": 12,
        "checkouts": 84,
        "vsl_visits": 610,
        "total_views": 185000,
        "max_views": 94000,
        "performance_tier": "vendas",
        "reason_pt": "Exemplo demonstrativo de gancho de cozinha com alta conversão.",
        "has_transcript": True,
        "full_transcript": (
            "Stir one measured spoon of baking soda into warm lemon water before breakfast and watch your afternoon slump vanish. "
            "Supporting natural morning hydration steadies cravings before your first meal even hits the table. "
            "Save this video, comment yes below, and follow so I can send you the exact morning steps."
        ),
        "has_person": True,
        "two_people": False,
        "source": "demo_builtin",
        "scenes": [
            {
                "scene_index": 0,
                "role": "hook",
                "spoken_copy": "Stir one measured spoon of baking soda into warm lemon water before breakfast and watch your afternoon slump vanish.",
                "visual_prompt": "Ordinary lived-in home kitchen with ceramic bowl, clear glass, and classic baking soda carton on stone counter.",
                "action": "Nurse scoops baking soda with a metal spoon into a clear glass of warm water while speaking directly to the camera.",
                "camera": "Front-facing 24mm smartphone counter framing, broad depth of field, zero zoom.",
            },
            {
                "scene_index": 1,
                "role": "mechanism",
                "spoken_copy": "Supporting natural morning hydration steadies cravings before your first meal even hits the table.",
                "visual_prompt": "Same kitchen counter and matte pastel scrubs.",
                "action": "Continues stirring gently in the clear glass while holding direct lens contact.",
                "camera": "Static locked 24mm smartphone camera at chest-to-eye height.",
            },
            {
                "scene_index": 2,
                "role": "cta",
                "spoken_copy": "Save this video, comment yes below, and follow so I can send you the exact morning steps.",
                "visual_prompt": "Same kitchen setting with glass resting steadily on counter.",
                "action": "Sets spoon down beside the glass and gives a warm, confident nod to the camera.",
                "camera": "Static locked 24mm smartphone camera.",
            },
        ],
    },
    {
        "viral_id": "DEMO_EN_POV_02",
        "format_code": "DEMO_F02",
        "title": "Hands-Only Countertop Fizz Mix (POV)",
        "language": "en",
        "niche": "wellness",
        "sales": 4,
        "checkouts": 39,
        "vsl_visits": 320,
        "total_views": 72000,
        "max_views": 48000,
        "performance_tier": "viralizando",
        "reason_pt": "Formato POV só mãos na bancada sem apresentador.",
        "has_transcript": True,
        "full_transcript": (
            "Watch what happens in five seconds when warm citrus meets a pinch of mineral baking soda in this glass bowl. "
            "That clean natural reaction is why this thirty-second morning prep beats complicated routines. "
            "Save this recipe and comment yes if you want the exact measurements."
        ),
        "has_person": False,
        "two_people": False,
        "source": "demo_builtin",
        "scenes": [
            {
                "scene_index": 0,
                "role": "hook",
                "spoken_copy": "Watch what happens in five seconds when warm citrus meets a pinch of mineral baking soda in this glass bowl.",
                "visual_prompt": "Overhead tabletop smartphone shot over marble kitchen counter with clear glass bowl and halved lemon.",
                "action": "Both adult hands squeeze lemon juice over baking soda in the glass bowl showing real fizzing.",
                "camera": "Top-down 24mm smartphone POV, static locked.",
            },
            {
                "scene_index": 1,
                "role": "mechanism",
                "spoken_copy": "That clean natural reaction is why this thirty-second morning prep beats complicated routines.",
                "visual_prompt": "Same marble counter and glass bowl.",
                "action": "Stirs mixture smoothly with a metal spoon keeping all props visible.",
                "camera": "Top-down 24mm smartphone POV, static locked.",
            },
            {
                "scene_index": 2,
                "role": "cta",
                "spoken_copy": "Save this recipe and comment yes if you want the exact measurements.",
                "visual_prompt": "Same marble counter with prepared clear glass.",
                "action": "Sets spoon neatly beside the glass on the counter.",
                "camera": "Top-down 24mm smartphone POV, static locked.",
            },
        ],
    },
    {
        "viral_id": "DEMO_DE_MORGEN_03",
        "format_code": "DEMO_F03",
        "title": "Morgendliches Küchen-Ritual (DE)",
        "language": "de",
        "niche": "vitality",
        "sales": 3,
        "checkouts": 24,
        "vsl_visits": 190,
        "total_views": 41000,
        "max_views": 29000,
        "performance_tier": "teste",
        "reason_pt": "Teste ativo em alemão com CTA no primeiro comentário.",
        "has_transcript": True,
        "full_transcript": (
            "Bevor du morgens deinen ersten Kaffee trinkst, probiere diesen einfachen Teelöffel-Trick direkt am Küchentisch. "
            "Diese kurze Routine unterstützt dein natürliches Gleichgewicht ohne komplizierten Plan. "
            "Speichere dieses Video und den Link zum kompletten Rezept findest du direkt im ersten Kommentar."
        ),
        "has_person": True,
        "two_people": False,
        "source": "demo_builtin",
        "scenes": [
            {
                "scene_index": 0,
                "role": "hook",
                "spoken_copy": "Bevor du morgens deinen ersten Kaffee trinkst, probiere diesen einfachen Teelöffel-Trick direkt am Küchentisch.",
                "visual_prompt": "Bright European-style home kitchen counter with glass cup and teaspoon.",
                "action": "Specialist scoops dry culinary ingredient into a glass of warm water.",
                "camera": "Front-facing 24mm smartphone framing, broad depth of field.",
            },
            {
                "scene_index": 1,
                "role": "mechanism",
                "spoken_copy": "Diese kurze Routine unterstützt dein natürliches Gleichgewicht ohne komplizierten Plan.",
                "visual_prompt": "Same kitchen counter.",
                "action": "Holds glass steadily at chest height while explaining calmly.",
                "camera": "Static locked 24mm smartphone framing.",
            },
            {
                "scene_index": 2,
                "role": "cta",
                "spoken_copy": "Speichere dieses Video und den Link zum kompletten Rezept findest du direkt im ersten Kommentar.",
                "visual_prompt": "Same kitchen counter.",
                "action": "Rests glass gently on counter and nods warmly toward camera.",
                "camera": "Static locked 24mm smartphone framing.",
            },
        ],
    },
    {
        "viral_id": "DEMO_FR_MATIN_04",
        "format_code": "DEMO_F04",
        "title": "Routine Matinale Cuisine (FR)",
        "language": "fr",
        "niche": "wellness",
        "sales": 0,
        "checkouts": 2,
        "vsl_visits": 45,
        "total_views": 3200,
        "max_views": 2100,
        "performance_tier": "seco",
        "reason_pt": "Exemplo de formato frio para iterar novo gancho.",
        "has_transcript": True,
        "full_transcript": (
            "Avant de commencer ta journée, regarde ce que cette cuillère matinale change dans ton verre d'eau tiède. "
            "C'est un geste simple qui soutient ton énergie naturelle dès le réveil. "
            "Enregistre cette vidéo et retrouve le lien complet dans le premier commentaire."
        ),
        "has_person": True,
        "two_people": False,
        "source": "demo_builtin",
        "scenes": [
            {
                "scene_index": 0,
                "role": "hook",
                "spoken_copy": "Avant de commencer ta journée, regarde ce que cette cuillère matinale change dans ton verre d'eau tiède.",
                "visual_prompt": "Everyday home kitchen with ceramic cup and spoon.",
                "action": "Stirs spoon in clear glass on countertop.",
                "camera": "24mm smartphone counter framing.",
            },
            {
                "scene_index": 1,
                "role": "mechanism",
                "spoken_copy": "C'est un geste simple qui soutient ton énergie naturelle dès le réveil.",
                "visual_prompt": "Same kitchen.",
                "action": "Holds glass naturally while speaking to camera.",
                "camera": "Static 24mm smartphone framing.",
            },
            {
                "scene_index": 2,
                "role": "cta",
                "spoken_copy": "Enregistre cette vidéo et retrouve le lien complet dans le premier commentaire.",
                "visual_prompt": "Same kitchen.",
                "action": "Sets glass down calmly and smiles.",
                "camera": "Static 24mm smartphone framing.",
            },
        ],
    },
]


class ViralLibrary:
    """Loads, filters, sorts, and syncs the portable `virals_catalog.json` bank."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = resolve_data_dir(data_dir)
        self.catalog_path = self.data_dir / "virals_catalog.json"

    def _normalize_item(self, raw: dict[str, Any]) -> ViralCatalogItem:
        scenes_raw = raw.get("scenes") or []
        norm_scenes: list[ViralSceneItem] = []
        for idx, sc in enumerate(scenes_raw):
            if isinstance(sc, ViralSceneItem):
                norm_scenes.append(sc)
            elif isinstance(sc, dict):
                norm_scenes.append(
                    ViralSceneItem(
                        scene_index=int(sc.get("scene_index", idx)),
                        role=str(sc.get("role") or ("hook" if idx == 0 else ("cta" if idx == len(scenes_raw) - 1 else "mechanism"))),
                        spoken_copy=str(sc.get("spoken_copy") or sc.get("speech") or sc.get("dialogue") or sc.get("fala") or ""),
                        visual_prompt=str(sc.get("visual_prompt") or sc.get("image_prompt") or ""),
                        action=str(sc.get("action") or sc.get("act") or ""),
                        camera=str(sc.get("camera") or ""),
                    )
                )

        full_tx = str(raw.get("full_transcript") or "").strip()
        if not full_tx and norm_scenes:
            full_tx = " ".join(s.spoken_copy.strip() for s in norm_scenes if s.spoken_copy.strip())

        has_tx = bool(raw.get("has_transcript", bool(full_tx)))
        tier = str(raw.get("performance_tier") or "teste").lower()
        if tier not in ("vendas", "viralizando", "teste", "seco"):
            tier = "vendas" if int(raw.get("sales") or 0) > 0 else ("viralizando" if int(raw.get("max_views") or 0) >= 20000 else "teste")

        return ViralCatalogItem(
            viral_id=str(raw.get("viral_id") or raw.get("format_code") or f"V_{len(norm_scenes)}"),
            format_code=str(raw.get("format_code") or ""),
            title=str(raw.get("title") or raw.get("format_code") or "Untitled Viral"),
            language=str(raw.get("language") or "en").lower()[:2],
            niche=str(raw.get("niche") or "wellness").lower(),
            sales=int(raw.get("sales") or 0),
            checkouts=int(raw.get("checkouts") or 0),
            vsl_visits=int(raw.get("vsl_visits") or 0),
            total_views=int(raw.get("total_views") or 0),
            max_views=int(raw.get("max_views") or 0),
            performance_tier=tier,  # type: ignore[arg-type]
            reason_pt=str(raw.get("reason_pt") or ""),
            has_transcript=has_tx,
            full_transcript=full_tx,
            scenes=norm_scenes,
            has_person=bool(raw.get("has_person", True)),
            two_people=bool(raw.get("two_people", False)),
            source=str(raw.get("source") or "catalog"),
            metadata=dict(raw.get("metadata") or {}),
        )

    def load_all(self) -> list[ViralCatalogItem]:
        if not self.catalog_path.exists():
            return [self._normalize_item(item) for item in _DEMO_VIRALS]
        try:
            raw = json.loads(self.catalog_path.read_text(encoding="utf-8"))
        except Exception:
            return [self._normalize_item(item) for item in _DEMO_VIRALS]

        rows = raw.get("items") if isinstance(raw, dict) else raw
        if not isinstance(rows, list) or not rows:
            return [self._normalize_item(item) for item in _DEMO_VIRALS]
        return [self._normalize_item(item) for item in rows if isinstance(item, dict)]

    def save_all(self, items: list[ViralCatalogItem]) -> Path:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "count": len(items),
            "items": [item.model_dump() for item in items],
        }
        self.catalog_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return self.catalog_path

    def list_virals(
        self,
        *,
        q: str = "",
        language: str = "",
        performance_tier: str = "",
        niche: str = "",
        has_transcript: bool | None = None,
        sort_by: str = "sales",
        limit: int = 100,
    ) -> list[ViralCatalogItem]:
        items = self.load_all()
        q_low = q.strip().lower()
        lang_low = language.strip().lower()
        tier_low = performance_tier.strip().lower()
        niche_low = niche.strip().lower()

        filtered: list[ViralCatalogItem] = []
        for it in items:
            if lang_low and it.language.lower() != lang_low:
                continue
            if tier_low and it.performance_tier.lower() != tier_low:
                continue
            if niche_low and niche_low not in it.niche.lower():
                continue
            if has_transcript is not None and bool(it.has_transcript) != bool(has_transcript):
                continue
            if q_low:
                hay = f"{it.viral_id} {it.format_code} {it.title} {it.niche} {it.full_transcript} {it.reason_pt}".lower()
                if q_low not in hay:
                    continue
            filtered.append(it)

        sort_key_map = {
            "sales": lambda x: (x.sales, x.checkouts, x.max_views, x.total_views),
            "checkouts": lambda x: (x.checkouts, x.sales, x.max_views),
            "max_views": lambda x: (x.max_views, x.total_views, x.sales),
            "total_views": lambda x: (x.total_views, x.max_views, x.sales),
        }
        key_fn = sort_key_map.get(sort_by, sort_key_map["sales"])
        filtered.sort(key=key_fn, reverse=True)
        return filtered[: max(1, int(limit))]

    def get_viral(self, viral_id: str) -> ViralCatalogItem | None:
        target = viral_id.strip()
        for it in self.load_all():
            if it.viral_id == target or (it.format_code and it.format_code == target):
                return it
        return None

    def upsert_item(self, item: ViralCatalogItem) -> ViralCatalogItem:
        items = self.load_all() if self.catalog_path.exists() else []
        updated = False
        for i, existing in enumerate(items):
            if existing.viral_id == item.viral_id:
                items[i] = item
                updated = True
                break
        if not updated:
            items.insert(0, item)
        self.save_all(items)
        return item

    def sync_via_adapter(
        self,
        *,
        recipes_file: str = "",
        sales_file: str = "",
        ranking_file: str = "",
        spy_db_file: str = "",
    ) -> dict[str, Any]:
        """Optionally calls `adapters.viral_catalog_sync` when installed and configured."""
        try:
            from adapters import viral_catalog_sync  # type: ignore
        except Exception as exc:
            items = self.load_all()
            return {"ok": True, "synced": len(items), "source": "local_catalog", "note": f"Adapter unavailable: {exc}"}

        try:
            from flow_engine.config import FlowStudioConfig  # type: ignore

            cfg = FlowStudioConfig.from_env()
            cfg.data_dir = self.data_dir
        except Exception:
            cfg = None

        if hasattr(viral_catalog_sync, "sync_catalog"):
            res = viral_catalog_sync.sync_catalog(
                config=cfg,
                recipes_file=recipes_file or None,
                sales_file=sales_file or None,
                ranking_file=ranking_file or None,
                spy_db_file=spy_db_file or None,
                output_path=self.catalog_path,
            )
            items = self.load_all()
            return {"ok": True, "synced": len(items), "adapter_result": res, "catalog_path": str(self.catalog_path)}

        items = self.load_all()
        return {"ok": True, "synced": len(items), "source": "local_catalog"}

    def import_mp4(
        self,
        mp4_path: Path | str,
        *,
        title: str | None = None,
        language: str = "auto",
        niche: str = "wellness",
        format_code: str | None = None,
        target_scenes: int = 3,
    ) -> dict[str, Any]:
        src = Path(mp4_path)
        if not src.exists():
            return {"ok": False, "error": f"MP4 file not found: {src}"}
        try:
            from adapters import viral_catalog_sync  # type: ignore
        except Exception as exc:
            return {"ok": False, "error": f"adapters.viral_catalog_sync unavailable: {exc}"}

        try:
            from flow_engine.config import FlowStudioConfig  # type: ignore

            cfg = FlowStudioConfig.from_env()
            cfg.data_dir = self.data_dir
        except Exception:
            cfg = None

        if not hasattr(viral_catalog_sync, "import_mp4_to_viral"):
            return {"ok": False, "error": "import_mp4_to_viral not found in adapters.viral_catalog_sync"}

        res = viral_catalog_sync.import_mp4_to_viral(
            src,
            config=cfg,
            title=title,
            language=language,
            niche=niche,
            format_code=format_code,
            target_scenes=target_scenes,
        )
        if not res.get("ok"):
            return dict(res)
        return {
            "ok": True,
            "item": res.get("item"),
            "catalog_path": str(res.get("catalog_path") or self.catalog_path),
            "whisper_ok": bool(res.get("whisper_ok")),
        }
