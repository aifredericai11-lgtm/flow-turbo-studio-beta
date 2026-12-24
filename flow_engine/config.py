"""
Cross-platform, zero-hardcoded-path configuration for Flow Studio Kit.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv


_POWER_ALIASES = {
    "1": "normal",
    "normal": "normal",
    "safe": "normal",
    "seguro": "normal",
    "2": "turbo",
    "turbo": "turbo",
    "mais": "turbo",
    "more": "turbo",
    "3": "max",
    "max": "max",
    "maximo": "max",
    "máximo": "max",
}

POWER_MODES: dict[str, dict[str, Any]] = {
    "normal": {
        "label": "Modo Normal (Seguro — PACK-4, zero Atividade Incomum)",
        "video_chunk_max": 4,
        "max_workers": 8,
        "upload_cooldown_s": 20.0,
    },
    "turbo": {
        "label": "Modo Mais Geracoes (Equilibrado — 12x, ~100-120 videos/h)",
        "video_chunk_max": 12,
        "max_workers": 14,
        "upload_cooldown_s": 12.0,
    },
    "max": {
        "label": "Modo Potencia Maxima (Conta e Risco — 23x Super-Batch)",
        "video_chunk_max": 23,
        "max_workers": 23,
        "upload_cooldown_s": 6.0,
    },
}


def normalize_power_mode(raw: str | None) -> str:
    k = str(raw or "normal").strip().lower()
    return _POWER_ALIASES.get(k, "normal")


def _default_local_data_root() -> Path:
    """Return an OS-appropriate user data directory (XDG / AppData / Application Support)."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / "flow-studio-kit"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "flow-studio-kit"
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".local" / "share")
    return base / "flow-studio-kit"


def _parse_ports(raw: str | None, scan_end: int = 9236) -> list[int]:
    if not raw or not raw.strip():
        return list(range(9225, max(9225, scan_end) + 1))
    ports: list[int] = []
    for part in raw.split(","):
        p_str = part.strip()
        if not p_str:
            continue
        if "-" in p_str:
            a_s, b_s = p_str.split("-", 1)
            try:
                a, b = int(a_s), int(b_s)
                ports.extend(range(min(a, b), max(a, b) + 1))
            except ValueError:
                continue
        else:
            try:
                ports.append(int(p_str))
            except ValueError:
                continue
    return list(dict.fromkeys(ports)) or [9225]


@dataclass
class FlowStudioConfig:
    """Central configuration loaded from environment / `.env` without hardcoded user paths."""

    project_root: Path = field(default_factory=lambda: Path(__file__).resolve().parent.parent)
    data_dir: Path = field(default_factory=lambda: _default_local_data_root() / "data")
    output_dir: Path = field(default_factory=lambda: Path.cwd() / "outputs")
    recipes_dir: Path = field(default_factory=lambda: Path.cwd() / "recipes")
    models_dir: Path = field(default_factory=lambda: _default_local_data_root() / "models")
    work_dir: Path = field(default_factory=lambda: _default_local_data_root() / "work")
    fonts_dir: Path = field(default_factory=lambda: Path(__file__).resolve().parent.parent / "fonts")
    extension_dir: Path = field(
        default_factory=lambda: Path(__file__).resolve().parent.parent / "extensao_flow_rpc"
    )

    cdp_ports: list[int] = field(default_factory=lambda: list(range(9225, 9237)))
    default_cdp_url: str = "http://127.0.0.1:9225"

    default_video_model: str = "veo_3_1_i2v_lite_low_priority"
    default_image_model: str = "BELUGA"
    power_mode: str = "normal"
    max_workers: int = 8
    video_chunk_max: int = 4
    upload_cooldown_s: float = 20.0
    video_block_quarantine_min: float = 10.0

    studio_host: str = "127.0.0.1"
    studio_port: int = 8788

    # Optional external plugins / adapters (blank = disabled)
    webhook_url: str = ""
    webhook_token: str = ""
    webhook_timeout_s: float = 5.0
    rclone_remote: str = ""
    hub_url: str = ""
    hub_enabled: bool = False
    zerum_staging_dir: str = ""
    viral_recipes_file: str = ""
    viral_sales_file: str = ""
    viral_ranking_file: str = ""
    spy_db_file: str = ""
    llm_provider: str = "auto"
    llm_model: str = ""
    gemini_api_key: str = ""
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    anthropic_api_key: str = ""

    def __post_init__(self) -> None:
        for attr in (
            "project_root",
            "data_dir",
            "output_dir",
            "recipes_dir",
            "models_dir",
            "work_dir",
            "fonts_dir",
            "extension_dir",
        ):
            val = getattr(self, attr)
            if not isinstance(val, Path):
                setattr(self, attr, Path(str(val)))

    @property
    def cdp_urls(self) -> list[str]:
        return [f"http://127.0.0.1:{p}" for p in self.cdp_ports]

    @property
    def accounts_config_path(self) -> Path:
        return self.data_dir / "accounts_flow.json"

    @property
    def telemetry_path(self) -> Path:
        return self.data_dir / "telemetry_live.json"

    @property
    def jobs_db_path(self) -> Path:
        return self.data_dir / "jobs.json"

    @property
    def frame_cache_path(self) -> Path:
        return self.data_dir / "frame_matrix_cache.json"

    @property
    def virals_catalog_path(self) -> Path:
        return self.data_dir / "virals_catalog.json"

    def ensure_dirs(self) -> None:
        for d in (
            self.data_dir,
            self.output_dir,
            self.recipes_dir,
            self.models_dir,
            self.work_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(
        cls,
        env_file: str | Path | None = None,
        project_root: str | Path | None = None,
    ) -> "FlowStudioConfig":
        root = Path(project_root).resolve() if project_root else Path(__file__).resolve().parent.parent
        dotenv_path = Path(env_file) if env_file else (root / ".env")
        if dotenv_path.is_file():
            load_dotenv(dotenv_path=dotenv_path, override=False)

        local_root = _default_local_data_root()
        data_dir = Path(os.environ.get("FLOW_DATA_DIR") or (root / "data")).expanduser().resolve()
        output_dir = Path(os.environ.get("FLOW_OUTPUT_DIR") or (root / "outputs")).expanduser().resolve()
        recipes_dir = Path(os.environ.get("FLOW_RECIPES_DIR") or (root / "recipes")).expanduser().resolve()
        models_dir = Path(os.environ.get("FLOW_MODELS_DIR") or (local_root / "models")).expanduser().resolve()
        work_dir = Path(os.environ.get("FLOW_WORK_DIR") or (local_root / "work")).expanduser().resolve()
        fonts_env = os.environ.get("FLOW_FONTS_DIR", "").strip()
        fonts_dir = Path(fonts_env).expanduser().resolve() if fonts_env else (root / "fonts")

        scan_end = int(os.environ.get("FLOW_CDP_SCAN_END") or "9236")
        ports = _parse_ports(os.environ.get("FLOW_CDP_PORTS"), scan_end=scan_end)
        primary_port = ports[0] if ports else 9225

        cfg = cls(
            project_root=root,
            data_dir=data_dir,
            output_dir=output_dir,
            recipes_dir=recipes_dir,
            models_dir=models_dir,
            work_dir=work_dir,
            fonts_dir=fonts_dir,
            extension_dir=root / "extensao_flow_rpc",
            cdp_ports=ports,
            default_cdp_url=f"http://127.0.0.1:{primary_port}",
            default_video_model=os.environ.get("FLOW_DEFAULT_VIDEO_MODEL") or "veo_3_1_i2v_lite_low_priority",
            default_image_model=os.environ.get("FLOW_DEFAULT_IMAGE_MODEL") or "BELUGA",
            power_mode=(os.environ.get("FLOW_POWER_MODE") or "normal").strip().lower(),
            max_workers=max(1, int(os.environ.get("FLOW_MAX_WORKERS") or os.environ.get("MAX_WORKERS_FLOW_PARALELO") or "8")),
            video_chunk_max=min(23, max(1, int(os.environ.get("FLOW_VIDEO_CHUNK_MAX") or "4"))),
            upload_cooldown_s=float(os.environ.get("FLOW_UPLOAD_COOLDOWN_S") or "20"),
            video_block_quarantine_min=float(os.environ.get("FLOW_VIDEO_BLOCK_QUARANTINE_MIN") or "10"),
            studio_host=os.environ.get("FLOW_STUDIO_HOST") or "127.0.0.1",
            studio_port=int(os.environ.get("FLOW_STUDIO_PORT") or os.environ.get("STUDIO_PORT") or "8788"),
            webhook_url=os.environ.get("FLOW_WEBHOOK_URL", "").strip(),
            webhook_token=os.environ.get("FLOW_WEBHOOK_TOKEN", "").strip(),
            webhook_timeout_s=float(os.environ.get("FLOW_WEBHOOK_TIMEOUT_S") or "5.0"),
            rclone_remote=os.environ.get("FLOW_RCLONE_REMOTE", "").strip(),
            hub_url=os.environ.get("FLOW_HUB_URL", "").strip(),
            hub_enabled=os.environ.get("FLOW_HUB_ENABLED", "0").strip() in ("1", "true", "yes"),
            zerum_staging_dir=os.environ.get("FLOW_ZERUM_STAGING_DIR", "").strip(),
            viral_recipes_file=os.environ.get("FLOW_VIRAL_RECIPES_FILE", "").strip(),
            viral_sales_file=os.environ.get("FLOW_VIRAL_SALES_FILE", "").strip(),
            viral_ranking_file=os.environ.get("FLOW_VIRAL_RANKING_FILE", "").strip(),
            spy_db_file=os.environ.get("FLOW_SPY_DB_FILE", "").strip(),
            llm_provider=(os.environ.get("FLOW_LLM_PROVIDER") or "auto").strip().lower(),
            llm_model=os.environ.get("FLOW_LLM_MODEL", "").strip(),
            gemini_api_key=os.environ.get("GEMINI_API_KEY", "").strip(),
            openai_api_key=os.environ.get("OPENAI_API_KEY", "").strip(),
            openai_base_url=(os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").strip().rstrip("/"),
            anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY", "").strip(),
        )
        if os.environ.get("FLOW_POWER_MODE") and not os.environ.get("FLOW_VIDEO_CHUNK_MAX"):
            cfg.apply_power_mode(cfg.power_mode)
        return cfg

    def apply_power_mode(self, mode: str) -> dict[str, Any]:
        """Apply one of the 3 community power presets: normal, turbo, max."""
        key = normalize_power_mode(mode)
        preset = POWER_MODES[key]
        self.power_mode = key
        self.video_chunk_max = int(preset["video_chunk_max"])
        self.max_workers = int(preset["max_workers"])
        self.upload_cooldown_s = float(preset["upload_cooldown_s"])
        return preset

    def to_public_dict(self) -> dict[str, Any]:
        """Return safe non-secret config summary for REST/UI inspection."""
        return {
            "data_dir": str(self.data_dir),
            "output_dir": str(self.output_dir),
            "recipes_dir": str(self.recipes_dir),
            "models_dir": str(self.models_dir),
            "cdp_ports": self.cdp_ports,
            "default_video_model": self.default_video_model,
            "default_image_model": self.default_image_model,
            "power_mode": self.power_mode,
            "max_workers": self.max_workers,
            "video_chunk_max": self.video_chunk_max,
            "studio_host": self.studio_host,
            "studio_port": self.studio_port,
            "adapters": {
                "webhook_configured": bool(self.webhook_url),
                "rclone_configured": bool(self.rclone_remote),
                "hub_enabled": bool(self.hub_enabled and self.hub_url),
                "zerum_staging_configured": bool(self.zerum_staging_dir),
            },
        }
