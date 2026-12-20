"""
Pluggable AI Brainstorm Copilot (`adapters/llm_copilot.py`).

Provider priority when `FLOW_LLM_PROVIDER=auto`:
  1. Gemini (`GEMINI_API_KEY`)
  2. OpenAI-compatible (`OPENAI_API_KEY`, `OPENAI_BASE_URL`)
  3. Anthropic (`ANTHROPIC_API_KEY`)
  4. Chrome Flow CDP free text RPC (`FlowClient.generate_text` via `agJzFb`)
  5. Deterministic offline creative fallback (always succeeds without keys)
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import TYPE_CHECKING, Any

from flow_engine.config import FlowStudioConfig

if TYPE_CHECKING:
    from flow_engine.client import FlowClient

_SYSTEM_PROMPT = (
    "You are an elite UGC direct-response creative director helping the user brainstorm video hooks, "
    "mechanisms, visual setups, and CTAs on a 4-column visual puzzle board. "
    "Always reply in valid JSON with keys: "
    '"reply" (string, concise conversational guidance in the user\'s language) and '
    '"suggested_cards" (list of 2 to 4 objects, each with keys: '
    '"column" ["hook"|"mechanism"|"visual"|"cta"], "title", "text" [exact spoken copy or CTA line], '
    '"visual_prompt" [realistic 24mm smartphone scene description with pastel matte colors], '
    '"action" [physical action using props], "source_viral_id" [id from pinned virals or "ai"]).'
)


def _extract_json_block(raw_text: str) -> dict[str, Any] | None:
    txt = str(raw_text or "").strip()
    if not txt:
        return None
    # Strip markdown fences if present
    fenced = re.search(r"```(?:json)?\s*([\s\S]+?)\s*```", txt, re.I)
    if fenced:
        txt = fenced.group(1).strip()
    try:
        obj = json.loads(txt)
        return obj if isinstance(obj, dict) else None
    except Exception:
        m = re.search(r"\{[\s\S]+\}", txt)
        if m:
            try:
                obj = json.loads(m.group(0))
                return obj if isinstance(obj, dict) else None
            except Exception:
                return None
    return None


def _normalize_cards(raw_cards: Any, default_source: str = "ai") -> list[dict[str, str]]:
    if not isinstance(raw_cards, list):
        return []
    out: list[dict[str, str]] = []
    valid_cols = {"hook", "mechanism", "visual", "cta"}
    for c in raw_cards:
        if not isinstance(c, dict):
            continue
        col = str(c.get("column") or "hook").strip().lower()
        if col not in valid_cols:
            col = "hook"
        out.append(
            {
                "column": col,
                "title": str(c.get("title") or f"{col.title()} Idea").strip(),
                "text": str(c.get("text") or "").strip(),
                "visual_prompt": str(c.get("visual_prompt") or "").strip(),
                "action": str(c.get("action") or "").strip(),
                "source_viral_id": str(c.get("source_viral_id") or default_source).strip(),
            }
        )
    return out


class LLMCopilot:
    """Zero-hardcode pluggable Brainstorm Copilot supporting Gemini, OpenAI, Anthropic, Flow CDP, and offline fallback."""

    def __init__(
        self,
        config: FlowStudioConfig | None = None,
        flow_client: "FlowClient | None" = None,
        timeout_s: float = 25.0,
    ) -> None:
        self.config = config or FlowStudioConfig.from_env()
        self._flow_client = flow_client
        self.timeout_s = max(3.0, float(timeout_s))

    def _get_flow_client(self) -> "FlowClient":
        if self._flow_client is None:
            from flow_engine.client import FlowClient

            self._flow_client = FlowClient(self.config)
        return self._flow_client

    def _provider_chain(self) -> list[str]:
        pref = (self.config.llm_provider or "auto").strip().lower()
        available: list[str] = []
        if pref != "auto":
            available.append(pref)
        if self.config.gemini_api_key and "gemini" not in available:
            available.append("gemini")
        if self.config.openai_api_key and "openai" not in available:
            available.append("openai")
        if self.config.anthropic_api_key and "anthropic" not in available:
            available.append("anthropic")
        if "flow_cdp" not in available:
            available.append("flow_cdp")
        available.append("offline_heuristic")
        return available

    @property
    def provider_name(self) -> str:
        return self.active_provider()

    def active_provider(self) -> str:
        pref = (self.config.llm_provider or "auto").strip().lower()
        if pref in ("gemini", "openai", "anthropic", "flow_cdp", "offline_heuristic"):
            if pref == "gemini" and not self.config.gemini_api_key:
                pass
            elif pref == "openai" and not self.config.openai_api_key:
                pass
            elif pref == "anthropic" and not self.config.anthropic_api_key:
                pass
            else:
                return pref
        if self.config.gemini_api_key:
            return "gemini"
        if self.config.openai_api_key:
            return "openai"
        if self.config.anthropic_api_key:
            return "anthropic"
        try:
            if self._get_flow_client().discover_endpoints():
                return "flow_cdp"
        except Exception:
            pass
        return "offline_heuristic"

    def _build_user_prompt(
        self,
        *,
        message: str,
        pinned_virals: list[dict[str, Any]],
        board_cards: dict[str, Any],
        history: list[dict[str, Any]],
        language: str,
    ) -> str:
        pinned_summary = []
        for v in pinned_virals[:5]:
            pinned_summary.append(
                {
                    "viral_id": v.get("viral_id"),
                    "format_code": v.get("format_code"),
                    "title": v.get("title"),
                    "sales": v.get("sales", 0),
                    "max_views": v.get("max_views", 0),
                    "full_transcript": str(v.get("full_transcript") or "")[:450],
                }
            )
        hist_tail = [
            {"role": h.get("role", "user"), "content": str(h.get("content") or "")[:300]}
            for h in history[-6:]
            if isinstance(h, dict)
        ]
        ctx = {
            "target_language": language,
            "pinned_virals": pinned_summary,
            "current_board_cards": board_cards,
            "recent_chat": hist_tail,
            "user_request": message,
        }
        return json.dumps(ctx, ensure_ascii=False)

    def _call_gemini(self, user_prompt: str) -> str:
        model = self.config.llm_model or "gemini-2.5-flash"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={self.config.gemini_api_key}"
        payload = {
            "systemInstruction": {"parts": [{"text": _SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.6},
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return str(data["candidates"][0]["content"]["parts"][0]["text"])

    def _call_openai(self, user_prompt: str) -> str:
        model = self.config.llm_model or "gpt-4o-mini"
        url = f"{self.config.openai_base_url}/chat/completions"
        payload = {
            "model": model,
            "temperature": 0.6,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.config.openai_api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return str(data["choices"][0]["message"]["content"])

    def _call_anthropic(self, user_prompt: str) -> str:
        model = self.config.llm_model or "claude-3-5-haiku-latest"
        url = "https://api.anthropic.com/v1/messages"
        payload = {
            "model": model,
            "max_tokens": 1200,
            "system": _SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-api-key": self.config.anthropic_api_key,
                "anthropic-version": "2023-06-01",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return str(data["content"][0]["text"])

    def _call_flow_cdp(self, user_prompt: str) -> str:
        client = self._get_flow_client()
        r = client.generate_text(
            prompt=user_prompt,
            system_prompt=_SYSTEM_PROMPT,
            model=self.config.llm_model or "gemini-3-flash-preview",
        )
        if not r.get("ok"):
            raise RuntimeError(r.get("error") or "FLOW_CDP_UNAVAILABLE")
        return str(r.get("text") or "")

    @staticmethod
    def _offline_fallback(
        message: str,
        pinned_virals: list[dict[str, Any]],
        language: str,
    ) -> dict[str, Any]:
        lang = (language or "en").lower()
        topic = re.sub(r"\s+", " ", (message or "morning wellness routine").strip())[:70]
        top_viral = pinned_virals[0] if pinned_virals else {}
        src_id = str(top_viral.get("viral_id") or "ai")
        ref_note = f" (combinado com '{top_viral.get('title', src_id)}')" if top_viral else ""

        if lang == "de":
            cards = [
                {
                    "column": "hook",
                    "title": f"Neuer Hook · {topic[:24]}",
                    "text": f"Fast niemand bemerkt dieses kleine Detail am Morgen bei {topic}.",
                    "visual_prompt": "Unprocessed 24mm smartphone photo in a matte pastel kitchen with morning light.",
                    "action": "Holds ceramic bowl and glass pitcher calmly at counter height",
                    "source_viral_id": src_id,
                },
                {
                    "column": "mechanism",
                    "title": "Alltags-Mechanismus",
                    "text": "Wenn du diesen einen Löffel vor dem Frühstück einrührst, reagiert dein Körper sofort ruhiger.",
                    "visual_prompt": "Same matte pastel kitchen countertop, stirring spoon into clear glass of warm water.",
                    "action": "Slowly stirs ingredients with natural 5-finger grip",
                    "source_viral_id": src_id,
                },
                {
                    "column": "cta",
                    "title": "1. Kommentar CTA",
                    "text": "Schau dir den ersten Kommentar an, dort steht alles Schritt für Schritt.",
                    "visual_prompt": "Same speaker eye-level at counter, smiling warmly into the lens.",
                    "action": "Sets spoon down and speaks naturally to camera",
                    "source_viral_id": src_id,
                },
            ]
        elif lang == "pt":
            cards = [
                {
                    "column": "hook",
                    "title": f"Gancho Direto · {topic[:24]}",
                    "text": f"Quase ninguém percebe esse detalhe simples logo cedo sobre {topic}.",
                    "visual_prompt": "Raw 24mm smartphone photo in a bright pastel home kitchen, natural morning light.",
                    "action": "Holds ceramic bowl and wooden spoon naturally while speaking",
                    "source_viral_id": src_id,
                },
                {
                    "column": "mechanism",
                    "title": "Mecanismo Prático",
                    "text": "Quando você mistura isso na ordem certa antes do café, tudo muda na rotina.",
                    "visual_prompt": "Same pastel countertop, stirring ingredients in a clear glass.",
                    "action": "Mixes ingredients smoothly at countertop height",
                    "source_viral_id": src_id,
                },
                {
                    "column": "cta",
                    "title": "CTA Comentário",
                    "text": "Comenta sim aqui embaixo que eu te mando o passo a passo completo.",
                    "visual_prompt": "Same presenter eye-level, calm friendly expression looking into lens.",
                    "action": "Rests hands calmly near bowl while finishing sentence",
                    "source_viral_id": src_id,
                },
            ]
        else:
            cards = [
                {
                    "column": "hook",
                    "title": f"Pattern-Interrupt Hook · {topic[:22]}",
                    "text": f"Most people completely miss this simple morning detail about {topic}.",
                    "visual_prompt": "Unprocessed 24mm smartphone photo in a matte pastel kitchen, natural indoor light.",
                    "action": "Holds small ceramic bowl and spoon calmly at counter height",
                    "source_viral_id": src_id,
                },
                {
                    "column": "mechanism",
                    "title": "Visual Mechanism",
                    "text": "When you stir these two everyday items together first thing, your routine clicks effortlessly.",
                    "visual_prompt": "Same pastel countertop with ingredients neatly arranged, stirring in clear glass.",
                    "action": "Stirs glass smoothly with natural 5-finger hand movement",
                    "source_viral_id": src_id,
                },
                {
                    "column": "visual",
                    "title": "Pastel Kitchen Setup (24mm)",
                    "text": "24mm smartphone on counter, sage-gray matte top, natural ceiling light, lived-in kitchen.",
                    "visual_prompt": "24mm front smartphone shot, nurse in muted sage scrub top in a lived-in pastel kitchen with ceramic bowl and glass.",
                    "action": "Actively mixes bowl ingredients while speaking to camera",
                    "source_viral_id": src_id,
                },
                {
                    "column": "cta",
                    "title": "Comment Keyword CTA",
                    "text": "Comment yes below and I will send you the exact step-by-step recipe.",
                    "visual_prompt": "Same presenter looking directly into the smartphone lens at eye level.",
                    "action": "Sets spoon down and speaks warmly to camera",
                    "source_viral_id": src_id,
                },
            ]

        return {
            "ok": True,
            "provider": "offline_heuristic",
            "reply": f"Gerei sugestões estruturadas para '{topic}'{ref_note}. Clique em 'Jogar na Lousa' em qualquer cartão para montar novas combinações na matriz!",
            "suggested_cards": cards,
        }

    def brainstorm_chat(
        self,
        message: str,
        *,
        pinned_virals: list[dict[str, Any]] | None = None,
        board_cards: dict[str, Any] | None = None,
        history: list[dict[str, Any]] | None = None,
        language: str = "en",
    ) -> dict[str, Any]:
        pinned = list(pinned_virals or [])
        board = dict(board_cards or {})
        hist = list(history or [])
        user_prompt = self._build_user_prompt(
            message=message,
            pinned_virals=pinned,
            board_cards=board,
            history=hist,
            language=language,
        )
        default_src = str(pinned[0].get("viral_id") or "ai") if pinned else "ai"

        for provider in self._provider_chain():
            if provider == "offline_heuristic":
                return self._offline_fallback(message, pinned, language)
            try:
                if provider == "gemini" and self.config.gemini_api_key:
                    raw = self._call_gemini(user_prompt)
                elif provider == "openai" and self.config.openai_api_key:
                    raw = self._call_openai(user_prompt)
                elif provider == "anthropic" and self.config.anthropic_api_key:
                    raw = self._call_anthropic(user_prompt)
                elif provider == "flow_cdp":
                    raw = self._call_flow_cdp(user_prompt)
                else:
                    continue

                parsed = _extract_json_block(raw)
                if parsed and (parsed.get("reply") or parsed.get("suggested_cards")):
                    cards = _normalize_cards(parsed.get("suggested_cards"), default_source=default_src)
                    return {
                        "ok": True,
                        "provider": provider,
                        "reply": str(parsed.get("reply") or "Here are fresh ideas for your board.").strip(),
                        "suggested_cards": cards,
                    }
                if raw.strip():
                    return {
                        "ok": True,
                        "provider": provider,
                        "reply": raw.strip()[:1200],
                        "suggested_cards": [],
                    }
            except Exception:
                continue

        return self._offline_fallback(message, pinned, language)
