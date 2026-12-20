"""
Optional Viral Catalog Sync & MP4 Whisper Importer (`adapters/viral_catalog_sync.py`).

Zero hardcoded local paths: reads optional external JSON files only when configured via
`.env` (`FLOW_VIRAL_RECIPES_FILE`, `FLOW_VIRAL_SALES_FILE`, `FLOW_VIRAL_RANKING_FILE`,
`FLOW_SPY_DB_FILE`) or explicit arguments, and normalizes everything into
`config.data_dir / "virals_catalog.json"`.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from adapters.base import BaseAdapter
from flow_engine.audio_cut import get_media_duration, transcribe_words
from flow_engine.config import FlowStudioConfig

_ROLE_BY_INDEX = ("hook", "mechanism", "cta")


def _infer_language(cofre_or_text: str, default: str = "en") -> str:
    s = (cofre_or_text or "").strip().lower()
    if s.startswith(("de_", "de-", "de ")) or "deutsch" in s or "kommentar" in s:
        return "de"
    if s.startswith(("fr_", "fr-", "fr ")) or "commentaire" in s or "franc" in s:
        return "fr"
    if s.startswith(("pt_", "br_", "pt-", "br-")) or "comente" in s or "bicarbonato" in s:
        return "pt"
    if s.startswith(("es_", "es-")) or "comenta" in s:
        return "es"
    if s in ("en", "de", "fr", "pt", "es"):
        return s
    return default


def _infer_niche(cofre_name: str, taxonomy: dict[str, Any] | None = None, raw_niche: str = "") -> str:
    if raw_niche:
        return raw_niche.strip().lower()
    up = (cofre_name or "").upper()
    if "_ED" in up or up.startswith(("ED", "NAT", "FRED", "SODAPEAK")):
        return "ed"
    if "_WL" in up or up.startswith(("WL", "SOD", "DEWL", "FRWL", "MELT", "CIDRE")):
        return "wl"
    if "CAPILAR" in up:
        return "hair"
    if "PULMAO" in up:
        return "respiratory"
    if taxonomy and taxonomy.get("format"):
        fmt = str(taxonomy["format"]).upper()
        if fmt.startswith(("ED", "NAT", "FRED")):
            return "ed"
        if fmt.startswith(("SOD", "DEWL", "FRWL")):
            return "wl"
    return "general"


def _load_json_if_exists(path_str: str | Path | None) -> Any:
    if not path_str:
        return None
    p = Path(str(path_str)).expanduser()
    if not p.is_file():
        return None
    return json.loads(p.read_text(encoding="utf-8-sig"))


def _parse_sales_map(raw: Any) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    if not raw:
        return out
    items: list[dict[str, Any]] = []
    if isinstance(raw, dict):
        cv = raw.get("campeoes_vendedores") or raw.get("items") or []
        if isinstance(cv, list):
            items = [x for x in cv if isinstance(x, dict)]
        elif isinstance(cv, dict):
            items = [{"format_code": k, **v} for k, v in cv.items() if isinstance(v, dict)]
    elif isinstance(raw, list):
        items = [x for x in raw if isinstance(x, dict)]

    for it in items:
        code = str(it.get("format_code") or it.get("format") or "").strip().upper()
        if code:
            out[code] = it
    return out


def _parse_ranking_map(raw: Any) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    if not raw:
        return out
    mapping = None
    if isinstance(raw, dict):
        mapping = raw.get("formats_by_code") or raw.get("entries") or raw
    if isinstance(mapping, dict):
        for k, v in mapping.items():
            if isinstance(v, dict):
                code = str(v.get("format_code") or v.get("format_key") or k).strip().upper()
                if code:
                    out[code] = v
    elif isinstance(mapping, list):
        for v in mapping:
            if isinstance(v, dict):
                code = str(v.get("format_code") or v.get("format_key") or "").strip().upper()
                if code:
                    out[code] = v
    return out


def _lookup_metrics(
    fmt_code: str,
    taxonomy: dict[str, Any] | None,
    sales_map: dict[str, dict[str, Any]],
    ranking_map: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    candidates = [fmt_code.upper()]
    if taxonomy and taxonomy.get("format"):
        candidates.append(str(taxonomy["format"]).upper())
    prefix = fmt_code.split("_", 1)[0].upper()
    if prefix:
        candidates.append(prefix)

    sale_hit: dict[str, Any] = {}
    rank_hit: dict[str, Any] = {}
    for c in candidates:
        if not sale_hit and c in sales_map:
            sale_hit = sales_map[c]
        if not rank_hit and c in ranking_map:
            rank_hit = ranking_map[c]
    return sale_hit, rank_hit


def _compute_tier(
    *,
    sales: int,
    sales_status: str,
    degrau: str,
    cortado: bool,
    max_views: int,
    total_views: int,
) -> str:
    if sales > 0 or "CAMPEAO_VENDEDOR" in sales_status.upper():
        return "vendas"
    deg = degrau.upper().strip()
    if deg in ("CAMPEAO", "QUENTE") or max_views >= 10_000 or total_views >= 25_000:
        return "viralizando"
    if deg == "SECO" or cortado:
        return "seco"
    return "teste"


def _normalize_scene(idx: int, total: int, cena: dict[str, Any]) -> dict[str, Any]:
    default_role = _ROLE_BY_INDEX[min(idx, len(_ROLE_BY_INDEX) - 1)] if idx < 2 or idx == total - 1 else "mechanism"
    role = str(cena.get("role") or default_role)
    if idx == 0 and role in ("c1", "avatar_c1"):
        role = "hook"
    elif idx == total - 1 and total > 1 and role in ("c3", "cta_c3"):
        role = "cta"

    spoken = str(cena.get("spoken_copy") or cena.get("fala") or cena.get("speech") or "").strip()
    visual = str(cena.get("visual_prompt") or cena.get("s1_p1") or cena.get("s1_p2") or "").strip()
    action = str(cena.get("action") or cena.get("act") or "").strip()
    cam_parts = [
        str(cena.get("camera") or "").strip(),
        str(cena.get("camera_distance") or "").strip(),
        str(cena.get("camera_angle") or "").strip(),
        str(cena.get("lens_equiv") or "").strip(),
        str(cena.get("framing") or "").strip(),
    ]
    camera = ", ".join(p for p in cam_parts if p)
    return {
        "scene_index": idx,
        "role": role,
        "spoken_copy": spoken,
        "visual_prompt": visual,
        "action": action,
        "camera": camera,
    }


def _load_existing_catalog_items(catalog_path: Path) -> list[dict[str, Any]]:
    if not catalog_path.is_file():
        return []
    try:
        raw = json.loads(catalog_path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            return [x for x in raw if isinstance(x, dict)]
        if isinstance(raw, dict) and isinstance(raw.get("items"), list):
            return [x for x in raw["items"] if isinstance(x, dict)]
    except Exception:
        pass
    return []


def sync_catalog(
    config: FlowStudioConfig | None = None,
    *,
    recipes_file: str | Path | None = None,
    sales_file: str | Path | None = None,
    ranking_file: str | Path | None = None,
    spy_db_file: str | Path | None = None,
    output_path: str | Path | None = None,
) -> dict[str, Any]:
    """
    Synchronize optional Recipes, Sales, Ranking, and Spy DB JSON files into
    `config.data_dir / "virals_catalog.json"`. Preserves user-imported MP4 entries.
    """
    cfg = config or FlowStudioConfig.from_env()
    cfg.ensure_dirs()
    out_path = Path(output_path) if output_path else cfg.virals_catalog_path

    rec_src = recipes_file or cfg.viral_recipes_file
    sal_src = sales_file or cfg.viral_sales_file
    rnk_src = ranking_file or cfg.viral_ranking_file
    spy_src = spy_db_file or cfg.spy_db_file

    raw_recipes = _load_json_if_exists(rec_src)
    raw_sales = _load_json_if_exists(sal_src)
    raw_ranking = _load_json_if_exists(rnk_src)
    raw_spy = _load_json_if_exists(spy_src)

    sales_map = _parse_sales_map(raw_sales)
    ranking_map = _parse_ranking_map(raw_ranking)

    by_viral_id: dict[str, dict[str, Any]] = {}
    # Preserve previously imported MP4s
    for existing in _load_existing_catalog_items(out_path):
        if existing.get("source_type") == "mp4_import" and existing.get("viral_id"):
            by_viral_id[str(existing["viral_id"])] = existing

    # 1) Recipes (cofres -> formatos -> cenas)
    if isinstance(raw_recipes, dict) and isinstance(raw_recipes.get("cofres"), dict):
        for cofre_key, cofre_val in raw_recipes["cofres"].items():
            if not isinstance(cofre_val, dict):
                continue
            fmts_raw = cofre_val.get("formatos") or []
            fmt_list: list[dict[str, Any]] = []
            if isinstance(fmts_raw, list):
                fmt_list = [f for f in fmts_raw if isinstance(f, dict)]
            elif isinstance(fmts_raw, dict):
                fmt_list = [{"fmt_code": k, **v} for k, v in fmts_raw.items() if isinstance(v, dict)]

            for fmt in fmt_list:
                fmt_code = str(fmt.get("fmt_code") or fmt.get("format_code") or "").strip()
                if not fmt_code:
                    continue
                tax = fmt.get("hub_taxonomy") if isinstance(fmt.get("hub_taxonomy"), dict) else {}
                sale_hit, rank_hit = _lookup_metrics(fmt_code, tax, sales_map, ranking_map)
                cenas_raw = [c for c in (fmt.get("cenas") or []) if isinstance(c, dict)]
                scenes = [_normalize_scene(i, len(cenas_raw), c) for i, c in enumerate(cenas_raw)]
                full_transcript = " ".join(sc["spoken_copy"] for sc in scenes if sc["spoken_copy"]).strip()

                sales_cnt = int(sale_hit.get("sales") or 0)
                checkouts_cnt = int(sale_hit.get("checkouts") or 0)
                vsl_visits = int(sale_hit.get("vsl_visits") or 0)
                total_views = int(rank_hit.get("total_views") or sale_hit.get("total_views") or 0)
                max_views = int(rank_hit.get("max_views") or sale_hit.get("max_views") or 0)
                degrau = str(rank_hit.get("degrau") or "")
                reason_pt = str(rank_hit.get("reason_pt") or sale_hit.get("override_reason") or "").strip()

                vid = f"{cofre_key}::{fmt_code}"
                by_viral_id[vid] = {
                    "viral_id": vid,
                    "format_code": str(tax.get("format") or fmt_code.split("_", 1)[0]).upper(),
                    "title": str(fmt.get("nickname") or fmt_code),
                    "language": _infer_language(cofre_key),
                    "niche": _infer_niche(cofre_key, tax),
                    "sales": sales_cnt,
                    "checkouts": checkouts_cnt,
                    "vsl_visits": vsl_visits,
                    "total_views": total_views,
                    "max_views": max_views,
                    "performance_tier": _compute_tier(
                        sales=sales_cnt,
                        sales_status=str(sale_hit.get("status") or ""),
                        degrau=degrau,
                        cortado=bool(rank_hit.get("cortado")),
                        max_views=max_views,
                        total_views=total_views,
                    ),
                    "reason_pt": reason_pt,
                    "has_transcript": bool(full_transcript),
                    "full_transcript": full_transcript,
                    "scenes": scenes,
                    "has_person": bool(fmt.get("has_person", True)),
                    "two_people": bool(fmt.get("two_people", False)),
                    "source_type": "recipe",
                }

    # 2) Ranking/Sales entries without recipe body (so sales/tier data is still discoverable)
    seen_codes: set[str] = set()
    for vid_k, v_obj in by_viral_id.items():
        seen_codes.add(str(v_obj.get("format_code") or "").upper())
        if "::" in vid_k:
            raw_fmt = vid_k.split("::", 1)[1].upper()
            seen_codes.add(raw_fmt)
            seen_codes.add(raw_fmt.split("_", 1)[0])
    for code, rnk in ranking_map.items():
        if code in seen_codes or code.split("_", 1)[0] in seen_codes:
            continue
        sale_hit = sales_map.get(code, {})
        sales_cnt = int(sale_hit.get("sales") or 0)
        total_views = int(rnk.get("total_views") or sale_hit.get("total_views") or 0)
        max_views = int(rnk.get("max_views") or sale_hit.get("max_views") or 0)
        vid = f"RANK::{code}"
        by_viral_id[vid] = {
            "viral_id": vid,
            "format_code": code,
            "title": str(rnk.get("nickname") or code),
            "language": _infer_language(code),
            "niche": _infer_niche(code, None, str(rnk.get("niche") or "")),
            "sales": sales_cnt,
            "checkouts": int(sale_hit.get("checkouts") or 0),
            "vsl_visits": int(sale_hit.get("vsl_visits") or 0),
            "total_views": total_views,
            "max_views": max_views,
            "performance_tier": _compute_tier(
                sales=sales_cnt,
                sales_status=str(sale_hit.get("status") or ""),
                degrau=str(rnk.get("degrau") or ""),
                cortado=bool(rnk.get("cortado")),
                max_views=max_views,
                total_views=total_views,
            ),
            "reason_pt": str(rnk.get("reason_pt") or sale_hit.get("override_reason") or "").strip(),
            "has_transcript": False,
            "full_transcript": "",
            "scenes": [],
            "has_person": True,
            "two_people": False,
            "source_type": "ranking",
        }

    # 3) Spy DB reels (include saved / high-view / transcribed reels)
    if isinstance(raw_spy, dict) and raw_spy.get("reels"):
        reels_raw = raw_spy["reels"]
        reel_items = list(reels_raw.values()) if isinstance(reels_raw, dict) else list(reels_raw)
        saves_raw = raw_spy.get("saves") or {}
        for rv in reel_items:
            if not isinstance(rv, dict):
                continue
            rid = str(rv.get("reel_id") or "").strip()
            if not rid:
                continue
            views = int(rv.get("first_views") or rv.get("views") or 0)
            transcript = str(rv.get("transcript") or rv.get("full_transcript") or rv.get("fala") or "").strip()
            is_saved = bool(rv.get("saved")) or (f"reel:{rid}" in saves_raw) or (rid in saves_raw)
            if not transcript and not is_saved and views < 10_000:
                continue
            owner = str(rv.get("owner_name") or "Spy Reel").strip()
            niche_s = str(rv.get("nicho") or "general").strip()
            scenes_spy: list[dict[str, Any]] = []
            if transcript:
                scenes_spy = [
                    {
                        "scene_index": 0,
                        "role": "hook",
                        "spoken_copy": transcript,
                        "visual_prompt": "",
                        "action": "",
                        "camera": "",
                    }
                ]
            vid = f"SPY::{rid}"
            by_viral_id[vid] = {
                "viral_id": vid,
                "format_code": f"SPY_{rid[-6:]}",
                "title": f"{owner} ({rid[-6:]})",
                "language": _infer_language(transcript or niche_s),
                "niche": niche_s.lower(),
                "sales": 0,
                "checkouts": 0,
                "vsl_visits": 0,
                "total_views": views,
                "max_views": views,
                "performance_tier": "viralizando" if views >= 10_000 else "teste",
                "reason_pt": f"Spy reel by {owner}" + (" (saved)" if is_saved else ""),
                "has_transcript": bool(transcript),
                "full_transcript": transcript,
                "scenes": scenes_spy,
                "has_person": True,
                "two_people": False,
                "source_type": "spy",
                "duration_s": rv.get("duration_s"),
                "published_at": rv.get("published_at"),
            }

    items_sorted = sorted(
        by_viral_id.values(),
        key=lambda x: (
            int(x.get("sales") or 0),
            int(x.get("checkouts") or 0),
            int(x.get("max_views") or 0),
            int(x.get("total_views") or 0),
        ),
        reverse=True,
    )
    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(items_sorted),
        "sources": {
            "recipes_loaded": bool(raw_recipes),
            "sales_loaded": bool(raw_sales),
            "ranking_loaded": bool(raw_ranking),
            "spy_loaded": bool(raw_spy),
        },
        "items": items_sorted,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "catalog_path": str(out_path), "count": len(items_sorted), "sources": payload["sources"]}


def _split_words_into_scenes(words: list[dict[str, Any]], full_text: str, target_scenes: int = 3) -> list[dict[str, Any]]:
    n_sc = max(1, min(6, int(target_scenes)))
    if not words:
        chunks = [c.strip() for c in re.split(r"(?<=[.!?])\s+", full_text.strip()) if c.strip()]
        if not chunks:
            return []
        per = max(1, (len(chunks) + n_sc - 1) // n_sc)
        out = []
        for idx in range(n_sc):
            seg = " ".join(chunks[idx * per : (idx + 1) * per]).strip()
            if seg:
                role = "hook" if idx == 0 else ("cta" if idx == n_sc - 1 else "mechanism")
                out.append({"scene_index": len(out), "role": role, "spoken_copy": seg, "visual_prompt": "", "action": "", "camera": ""})
        return out

    total_w = len(words)
    per = max(1, (total_w + n_sc - 1) // n_sc)
    scenes: list[dict[str, Any]] = []
    for idx in range(n_sc):
        grp = words[idx * per : (idx + 1) * per]
        if not grp:
            continue
        spoken = " ".join(str(w.get("palavra") or "").strip() for w in grp).strip()
        role = "hook" if idx == 0 else ("cta" if idx == n_sc - 1 and n_sc > 1 else "mechanism")
        scenes.append(
            {
                "scene_index": len(scenes),
                "role": role,
                "spoken_copy": spoken,
                "visual_prompt": "",
                "action": "",
                "camera": "",
            }
        )
    return scenes


def import_mp4_to_viral(
    mp4_path: str | Path,
    *,
    config: FlowStudioConfig | None = None,
    title: str | None = None,
    language: str = "auto",
    niche: str = "general",
    format_code: str | None = None,
    target_scenes: int = 3,
    whisper_model: str = "small",
) -> dict[str, Any]:
    """Transcribe a standalone `.mp4` with faster-whisper into scene pieces and save to `virals_catalog.json`."""
    cfg = config or FlowStudioConfig.from_env()
    cfg.ensure_dirs()
    vp = Path(mp4_path).expanduser().resolve()
    if not vp.is_file():
        return {"ok": False, "error": f"MP4 file not found: {vp}"}

    trans = transcribe_words(vp, model_name=whisper_model)
    full_text = str(trans.get("texto") or "").strip()
    words = list(trans.get("palavras") or [])
    detected_lang = str(trans.get("idioma") or "en").lower() if language in ("", "auto") else language.lower()
    if detected_lang not in ("en", "de", "fr", "pt", "es"):
        detected_lang = "en"

    try:
        dur_s = round(float(trans.get("duracao_video_s") or get_media_duration(vp)), 2)
    except Exception:
        dur_s = 0.0

    scenes = _split_words_into_scenes(words, full_text, target_scenes=target_scenes)
    code = (format_code or f"IMP_{re.sub(r'[^A-Za-z0-9]+', '_', vp.stem).upper()[:18]}").strip("_")
    viral_id = f"MP4::{code}::{uuid.uuid4().hex[:6]}"
    item = {
        "viral_id": viral_id,
        "format_code": code,
        "title": title or vp.stem.replace("_", " "),
        "language": detected_lang,
        "niche": niche.strip().lower() or "general",
        "sales": 0,
        "checkouts": 0,
        "vsl_visits": 0,
        "total_views": 0,
        "max_views": 0,
        "performance_tier": "teste",
        "reason_pt": f"Imported MP4 ({dur_s}s)",
        "has_transcript": bool(full_text),
        "full_transcript": full_text,
        "scenes": scenes,
        "has_person": True,
        "two_people": False,
        "source_type": "mp4_import",
        "duration_s": dur_s,
    }

    items = _load_existing_catalog_items(cfg.virals_catalog_path)
    items.insert(0, item)
    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(items),
        "items": items,
    }
    cfg.virals_catalog_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "item": item, "catalog_path": str(cfg.virals_catalog_path), "whisper_ok": bool(trans.get("ok"))}


class ViralCatalogSyncAdapter(BaseAdapter):
    """Optional adapter wrapper around `sync_catalog`."""

    name = "viral_catalog_sync"

    def __init__(self, config: FlowStudioConfig) -> None:
        self.config = config

    def is_enabled(self) -> bool:
        return any(
            bool(x)
            for x in (
                self.config.viral_recipes_file,
                self.config.viral_sales_file,
                self.config.viral_ranking_file,
                self.config.spy_db_file,
            )
        )

    def on_event(self, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.is_enabled():
            return {"ok": False, "skipped": "disabled"}
        if event_type != "sync_virals":
            return {"ok": True, "skipped": f"ignored_{event_type}"}
        return sync_catalog(self.config)
