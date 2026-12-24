"""
FlowClient — Multi-Account Google Flow CDP RPC Client (`flow_engine/client.py`).

Features:
- Discovers active Chrome CDP endpoints dynamically (`config.cdp_ports` + `accounts_flow.json`).
- Capability auto-discovery via `catalogo()`: checks `costs["3"] == 0` on
  `veo_3_1_i2v_lite_low_priority` (`supports_video_lp`) so non-Ultra accounts stay
  exclusively on image generation (`ogiZ0b`) and ALL healthy Ultra accounts pool
  round-robin for 0-credit video LP.
- Clean `v0.5.4-clean` JS injection using native
  `window.grecaptcha.enterprise.execute` directly.
- Full DevTools recovery on `INCOMUM`: opens clean `about:blank`, clears cache +
  `Storage.clearDataForOrigin` (`local_storage` included, preserving Cookies &
  `www.google.com` reCAPTCHA trust anchor), runs explicit `Page.reload(ignoreCache=True)`,
  and rotates to `+ New Project` when needed.
- Distinguishes `USER_REQUESTS_THROTTLED` (LP queue busy -> migrate/backoff without
  wiping storage) from `INCOMUM` (`UNUSUAL_ACTIVITY` / `TOO_MUCH_TRAFFIC`).
"""

from __future__ import annotations

import asyncio
import base64
import itertools
import json
import mimetypes
import os
import re
import socket
import tempfile
import threading
import time
import urllib.request as _ur
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from flow_engine.config import FlowStudioConfig


class FlowEndpointState:
    def __init__(self, cdp_url: str) -> None:
        self.cdp_url = cdp_url.rstrip("/")
        self.reload_lock = threading.RLock()
        self.reload_event = threading.Event()
        self.reload_event.set()
        self.ultimo_reload_ts = 0.0
        self.dispatch_lock = threading.Lock()
        self.ultimo_dispatch_ts = 0.0
        self.ws_sem = threading.BoundedSemaphore(23)
        self.active_ws_count = 0
        self.img_ok_count = 0
        self.vid_ok_count = 0
        self.cooldown_until = 0.0
        self.last_event = "Ready"
        self.ws_cache_lock = threading.Lock()
        self.ws_url_cached: tuple[float, str] | None = None
        self.quota_imagem_esgotada: set[str] = set()
        self.poll_cond = threading.Condition()
        self.active_video_poll_ids: set[str] = set()
        self.last_video_poll_status: dict[str, dict[str, Any]] = {}
        self.last_video_poll_ts = 0.0
        self.video_poller_busy = False
        self.project_url: str = ""
        self.email: str = ""
        self.role: str = ""
        self.supports_video_lp: bool | None = None
        self.supports_video_checked_ts: float = 0.0
        self.model_costs_cache: dict[str, dict[str, Any]] = {}
        self.creditos_cache: int | None = None
        self.consecutive_incomum: int = 0
        self.consecutive_video_incomum: int = 0
        self.video_blocked_until: float = 0.0
        self.upload_blocked_until: float = 0.0
        self.auth_blocked: bool = False


class FlowClient:
    """Thread-safe, multi-account Google Flow RPC client over Chrome DevTools Protocol."""

    MAX_FLOW_PAGE_TABS = 2

    def __init__(self, config: FlowStudioConfig | None = None) -> None:
        self.config = config or FlowStudioConfig.from_env()
        self.config.ensure_dirs()
        self._endpoints_lock = threading.Lock()
        self._endpoints: dict[str, FlowEndpointState] = {}
        self._media_lock = threading.Lock()
        self._media_owner_cdp: dict[str, str] = {}
        self._media_source_file: dict[str, Path] = {}
        self._file_upload_cache: dict[tuple[str, int, str], str] = {}
        self._pool_lock = threading.Lock()
        self._active_pool_cache: tuple[float, list[str]] = (0.0, [])
        self._standby_pool_cache: list[str] = []
        self._rr_counter = itertools.count(0)
        self._thread_local = threading.local()
        self._last_telemetry_ts = 0.0

    @property
    def default_cdp_url(self) -> str:
        return self.config.default_cdp_url.rstrip("/")

    @staticmethod
    def _norm_cdp(cdp_url: str | None, fallback: str) -> str:
        return (cdp_url or fallback).strip().rstrip("/")

    def _load_accounts_registry(self) -> list[dict[str, Any]]:
        path = self.config.accounts_config_path
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            return list(data.get("contas") or data.get("accounts") or [])
        except Exception:
            return []

    def _save_accounts_registry(self, accounts: list[dict[str, Any]]) -> None:
        path = self.config.accounts_config_path
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "accounts": sorted(accounts, key=lambda x: int(x.get("slot") or x.get("port") or x.get("porta") or 9999)),
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _get_ep(self, cdp_url: str | None) -> FlowEndpointState:
        u = self._norm_cdp(cdp_url, self.default_cdp_url)
        with self._endpoints_lock:
            ep = self._endpoints.get(u)
            if ep is None:
                ep = FlowEndpointState(u)
                for cfg in self._load_accounts_registry():
                    cfg_cdp = str(cfg.get("cdp_url") or "")
                    if cfg_cdp and self._norm_cdp(cfg_cdp, u) == u:
                        ep.project_url = str(cfg.get("project_url") or "")
                        ep.email = str(cfg.get("email") or "")
                        ep.role = str(cfg.get("role") or "").strip().lower()
                        if "supports_video_lp" in cfg and cfg["supports_video_lp"] is not None:
                            ep.supports_video_lp = bool(cfg["supports_video_lp"])
                        bal = cfg.get("credits", cfg.get("ultimo_saldo_creditos"))
                        if bal is not None:
                            try:
                                ep.creditos_cache = int(bal)
                            except Exception:
                                pass
                self._endpoints[u] = ep
            return ep

    def _write_telemetry(self, force: bool = False) -> None:
        now = time.time()
        if not force and (now - self._last_telemetry_ts) < 0.8:
            return
        self._last_telemetry_ts = now
        try:
            with self._endpoints_lock:
                eps = {
                    k: {
                        "active_ws": v.active_ws_count,
                        "img_ok": v.img_ok_count,
                        "vid_ok": v.vid_ok_count,
                        "supports_video_lp": v.supports_video_lp,
                        "last_event": v.last_event,
                    }
                    for k, v in self._endpoints.items()
                }
            tp = self.config.telemetry_path
            tp.parent.mkdir(parents=True, exist_ok=True)
            tp.write_text(json.dumps({"ts": now, "endpoints": eps}, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    @staticmethod
    def _is_throttled(res: Any) -> bool:
        if not isinstance(res, dict):
            return False
        txt = f"{res.get('erro') or ''} {res.get('raw') or ''}"
        return "USER_REQUESTS_THROTTLED" in txt or "REQUESTS_THROTTLED" in txt

    @classmethod
    def _is_unusual(cls, res: Any) -> bool:
        if not isinstance(res, dict) or cls._is_throttled(res):
            return False
        raw = str(res.get("raw") or "")
        return (
            res.get("erro") in ("INCOMUM", "TRAFEGO")
            or "TOO_MUCH_TRAFFIC" in raw
            or "UNUSUAL_ACTIVITY" in raw
        )

    @staticmethod
    def _extract_flow_core_code(extension_dir: Path) -> str:
        core_js = extension_dir / "flow-core.js"
        return core_js.read_text(encoding="utf-8") if core_js.exists() else ""

    def discover_endpoints(self, force_scan: bool = False) -> list[str]:
        """Discover active Chrome CDP endpoints with an open Google Flow tab (<100ms)."""
        now = time.time()
        with self._pool_lock:
            if not force_scan and self._active_pool_cache[1] and (now - self._active_pool_cache[0]) < 60.0:
                return list(self._active_pool_cache[1])

        candidate_ports = list(self.config.cdp_ports)
        reg = self._load_accounts_registry()
        for cfg in reg:
            p = int(cfg.get("port") or cfg.get("porta") or 0)
            if p and p not in candidate_ports:
                candidate_ports.append(p)
        candidate_ports = list(dict.fromkeys(candidate_ports))

        email_by_port = {
            int(c.get("port") or c.get("porta") or 0): str(c.get("email") or "").strip().lower()
            for c in reg
            if (c.get("port") or c.get("porta"))
        }
        cfg_by_port = {
            int(c.get("port") or c.get("porta") or 0): c
            for c in reg
            if (c.get("port") or c.get("porta")) and c.get("active", c.get("ativa", True))
        }

        def _probe_port(port: int) -> tuple[int, str, list[dict[str, Any]]]:
            cdp = f"http://127.0.0.1:{port}"
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.10):
                    pass
                raw = _ur.urlopen(f"{cdp}/json/list", timeout=1.0).read()
                tabs = json.loads(raw)
                flow_tabs = [
                    t
                    for t in tabs
                    if t.get("type") == "page"
                    and (
                        "flow.google.com/project/" in str(t.get("url") or "")
                        or ("labs.google" in str(t.get("url") or "") and "/project/" in str(t.get("url") or ""))
                    )
                ]
                if not flow_tabs and port in cfg_by_port and cfg_by_port[port].get("project_url"):
                    if any(t.get("type") == "page" for t in tabs):
                        flow_tabs = [{"url": str(cfg_by_port[port]["project_url"]), "_needs_nav": True}]
                return port, cdp, flow_tabs
            except Exception:
                return port, cdp, []

        with ThreadPoolExecutor(max_workers=min(16, max(1, len(candidate_ports)))) as ex:
            scanned = list(ex.map(_probe_port, candidate_ports))

        ativas: list[str] = []
        standbys: list[str] = []
        seen_emails: set[str] = set()
        for port, cdp, flow_tabs in scanned:
            if not flow_tabs:
                continue
            ep = self._get_ep(cdp)
            tab_url = str(flow_tabs[0].get("url") or "")
            m_p = re.search(r"/project/([0-9a-fA-F-]{36})", tab_url)
            if m_p:
                ep.project_url = f"https://flow.google.com/project/{m_p.group(1)}"
            em = (ep.email or email_by_port.get(port) or "").strip().lower()
            if em and em in seen_emails:
                standbys.append(cdp)
                continue
            if em:
                seen_emails.add(em)
            ativas.append(cdp)

        with self._pool_lock:
            self._active_pool_cache = (now, list(ativas))
            self._standby_pool_cache = list(standbys)
        return ativas

    def _healthy_endpoints(
        self,
        *,
        exclude_u: str = "",
        for_upload: bool = False,
        for_video_lp: bool = False,
        require_omni: bool = False,
        role: str | None = None,
    ) -> list[str]:
        now = time.time()
        ativas = self.discover_endpoints()
        with self._pool_lock:
            standbys = list(self._standby_pool_cache)
        role_req = (role or "").strip().lower()

        def _ok(u: str) -> bool:
            if exclude_u and self._norm_cdp(u, self.default_cdp_url) == self._norm_cdp(exclude_u, self.default_cdp_url):
                return False
            ep = self._get_ep(u)
            if ep.auth_blocked or ep.cooldown_until > now:
                return False
            if for_upload and ep.upload_blocked_until > now:
                return False
            if for_video_lp:
                if ep.video_blocked_until > now:
                    return False
                if ep.supports_video_lp is False:
                    return False
                if ep.role == "images_only" and ep.supports_video_lp is not True:
                    return False
            if require_omni and ep.creditos_cache is not None and ep.creditos_cache <= 0:
                return False
            if role_req and ep.role and ep.role != role_req:
                return False
            return True

        primary = [u for u in ativas if _ok(u)]
        if primary:
            return primary
        return [u for u in standbys if _ok(u)]

    def choose_endpoint(
        self,
        *,
        for_video_lp: bool = False,
        require_omni: bool = False,
        min_credits: int = 24,
        role: str | None = None,
    ) -> str:
        ativas = self.discover_endpoints()
        if not ativas:
            return self.default_cdp_url

        if for_video_lp:
            # Ensure capabilities are probed on endpoints with unknown LP support
            for u in ativas:
                ep = self._get_ep(u)
                if ep.supports_video_lp is None and (time.time() - ep.supports_video_checked_ts) > 120.0:
                    try:
                        self.get_account_status(u)
                    except Exception:
                        pass
            lp_ok = self._healthy_endpoints(for_video_lp=True)
            if lp_ok:
                return lp_ok[next(self._rr_counter) % len(lp_ok)]

        if require_omni:
            with_bal: list[tuple[int, str]] = []
            unknown_bal: list[str] = []
            for u in self._healthy_endpoints(for_video_lp=False):
                ep = self._get_ep(u)
                if ep.creditos_cache is None:
                    unknown_bal.append(u)
                elif ep.creditos_cache >= min_credits:
                    with_bal.append((ep.creditos_cache, u))
            if with_bal:
                with_bal.sort(reverse=True)
                return with_bal[next(self._rr_counter) % len(with_bal)][1]
            if unknown_bal:
                return unknown_bal[next(self._rr_counter) % len(unknown_bal)]

        candidates = self._healthy_endpoints(for_upload=(not for_video_lp), role=role)
        if not candidates:
            candidates = ativas
        return candidates[next(self._rr_counter) % len(candidates)]

    @contextmanager
    def use_endpoint(self, cdp_url: str | None):
        prev = getattr(self._thread_local, "pinned_cdp_url", None)
        self._thread_local.pinned_cdp_url = self._norm_cdp(cdp_url, self.default_cdp_url) if cdp_url else None
        try:
            yield self._thread_local.pinned_cdp_url
        finally:
            self._thread_local.pinned_cdp_url = prev

    def _resolve_effective_cdp(
        self,
        cdp_url: str | None,
        *,
        owner_hint_ids: list[str] | None = None,
        for_video_lp: bool = False,
        role: str | None = None,
    ) -> str:
        if cdp_url and self._norm_cdp(cdp_url, self.default_cdp_url) != self.default_cdp_url:
            return self._norm_cdp(cdp_url, self.default_cdp_url)
        if owner_hint_ids:
            with self._media_lock:
                for hid in owner_hint_ids:
                    if hid and hid in self._media_owner_cdp:
                        cand = self._media_owner_cdp[hid]
                        if not for_video_lp or self._get_ep(cand).supports_video_lp is not False:
                            return cand
        pinned = getattr(self._thread_local, "pinned_cdp_url", None)
        if pinned:
            ep_p = self._get_ep(pinned)
            now = time.time()
            blocked = (
                ep_p.auth_blocked
                or ep_p.cooldown_until > now
                or (for_video_lp and (ep_p.video_blocked_until > now or ep_p.supports_video_lp is False))
            )
            if not blocked:
                return pinned
        return self.choose_endpoint(for_video_lp=for_video_lp, role=role)

    def _register_media(self, media_ids: list[str], cdp_url: str, source_file: Path | None = None) -> None:
        u = self._norm_cdp(cdp_url, self.default_cdp_url)
        ep = self._get_ep(u)
        rp = source_file.resolve() if (source_file and source_file.exists()) else None
        with self._media_lock:
            for mid in media_ids:
                if not mid:
                    continue
                self._media_owner_cdp[mid] = u
                self._media_owner_cdp[f"{mid}::proj"] = ep.project_url
                if rp is not None:
                    self._media_source_file[mid] = rp

    def _ensure_ref_on_endpoint(self, ref_id: str | None, target_cdp: str) -> str | None:
        if not ref_id:
            return ref_id
        u = self._norm_cdp(target_cdp, self.default_cdp_url)
        ep = self._get_ep(u)
        with self._media_lock:
            owner = self._media_owner_cdp.get(ref_id)
            owner_proj = self._media_owner_cdp.get(f"{ref_id}::proj") or ""
            src_path = self._media_source_file.get(ref_id)
        same_proj = (not ep.project_url) or (not owner_proj) or (ep.project_url == owner_proj)
        if (owner == u and same_proj) or src_path is None or not src_path.exists():
            return ref_id

        cache_key = (str(src_path), src_path.stat().st_mtime_ns, f"{u}::{ep.project_url}")
        with self._media_lock:
            cached = self._file_upload_cache.get(cache_key)
        if cached:
            return cached

        up = self._upload_direct(src_path, u, allow_failover=False)
        if isinstance(up, dict) and up.get("ok") and up.get("mediaId"):
            new_mid = str(up["mediaId"])
            with self._media_lock:
                self._file_upload_cache[cache_key] = new_mid
                self._media_owner_cdp[new_mid] = u
                self._media_owner_cdp[f"{new_mid}::proj"] = ep.project_url
                self._media_source_file[new_mid] = src_path
            return new_mid
        return ref_id

    @staticmethod
    def _reserve_cross_process_slot(cdp_url: str, interval_s: float) -> float:
        port_tag = re.sub(r"[^0-9a-zA-Z_-]+", "_", cdp_url.split(":")[-1] or "9225")
        lock_path = Path(tempfile.gettempdir()) / f"flow_studio_cdp_cadence_{port_tag}.slot"
        try:
            with open(lock_path, "a+b") as fh:
                if os.name == "nt":
                    import msvcrt

                    fh.seek(0)
                    if lock_path.stat().st_size == 0:
                        fh.write(b"0.0".ljust(32, b" "))
                        fh.flush()
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 32)
                else:
                    import fcntl

                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
                try:
                    fh.seek(0)
                    raw = fh.read(32).decode("ascii", errors="ignore").strip()
                    last_ts = float(raw) if raw else 0.0
                    now = time.time()
                    slot_ts = max(now, last_ts + interval_s)
                    fh.seek(0)
                    fh.write(f"{slot_ts:.6f}".ljust(32, " ").encode("ascii"))
                    fh.flush()
                    return max(0.0, slot_ts - now)
                finally:
                    if os.name == "nt":
                        import msvcrt

                        fh.seek(0)
                        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 32)
                    else:
                        import fcntl

                        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except Exception:
            return 0.0

    def _pace_dispatch(self, interval_s: float, cdp_url: str) -> None:
        ep = self._get_ep(cdp_url)
        with ep.dispatch_lock:
            now = time.time()
            local_wait = (ep.ultimo_dispatch_ts + interval_s) - now
            xproc_wait = self._reserve_cross_process_slot(cdp_url, interval_s)
            wait_s = max(0.0, local_wait, xproc_wait)
            ep.ultimo_dispatch_ts = max(now, now + wait_s)
        if wait_s > 0:
            time.sleep(wait_s)

    def _sanitize_cdp_tabs(self, u: str, max_page_tabs: int = 1) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        tabs = json.loads(_ur.urlopen(f"{u}/json/list", timeout=3.0).read())
        for t in tabs:
            tu = str(t.get("url") or "")
            if "omnibox-popup" in tu:
                tid = t.get("id")
                if tid:
                    try:
                        _ur.urlopen(f"{u}/json/close/{tid}", timeout=1.5).read()
                    except Exception:
                        pass

        page_tabs = [t for t in tabs if t.get("type") == "page"]
        if not page_tabs:
            return None, []

        def _rank(t: dict[str, Any]) -> int:
            tu = str(t.get("url") or "")
            if "/edit/" in tu:
                return 3
            if "flow.google.com/project/" in tu or ("labs.google" in tu and "/project/" in tu):
                return 0
            if "flow.google.com" in tu or "labs.google" in tu:
                return 1
            if tu in ("about:blank", "chrome://newtab/", ""):
                return 2
            return 3

        ordered = sorted(page_tabs, key=_rank)
        keep_limit = max(1, min(4, int(max_page_tabs)))
        keep = ordered[:keep_limit]
        keep_ids = {t.get("id") for t in keep}
        for extra in ordered[keep_limit:]:
            if _rank(extra) == 3:
                continue
            tid_e = extra.get("id")
            if tid_e and tid_e not in keep_ids:
                try:
                    _ur.urlopen(f"{u}/json/close/{tid_e}", timeout=2.5).read()
                except Exception:
                    pass
        return keep[0], keep

    def recover_session(
        self,
        cdp_url: str | None = None,
        force_new_project: bool = False,
        _bypass_cooldown: bool = False,
    ) -> bool:
        """
        Full clean recovery on `INCOMUM` using native page state:
        - Opens a clean `about:blank` tab and closes stale Flow tabs.
        - Runs `Network.clearBrowserCache` + `Storage.clearDataForOrigin` on `https://flow.google.com`
          (including `local_storage`, keeping Cookies and `www.google.com` reCAPTCHA trust anchor).
        - Navigates and executes explicit `Page.reload(ignoreCache=True)`.
        - Rotates to `+ New Project` when `force_new_project=True` or `consecutive_incomum >= 2`.
        """
        import websockets

        u = self._norm_cdp(cdp_url, self.default_cdp_url)
        ep = self._get_ep(u)
        if ep.auth_blocked and not _bypass_cooldown:
            return False

        ep.consecutive_incomum += 1
        create_new = bool(force_new_project or ep.consecutive_incomum >= 2)
        with ep.reload_lock:
            now = time.time()
            if not _bypass_cooldown and (now - ep.ultimo_reload_ts) < 16.0:
                return False
            ep.ultimo_reload_ts = now
            ep.reload_event.clear()
            with ep.dispatch_lock:
                ep.ultimo_dispatch_ts = max(ep.ultimo_dispatch_ts, now + 8.0)
            try:
                time.sleep(0.5)
                tabs = json.loads(_ur.urlopen(f"{u}/json/list", timeout=3.0).read())
                old_tabs = [t for t in tabs if t.get("type") == "page" and "/edit/" not in str(t.get("url") or "")]
                old_proj_url = ""
                saw_404 = False
                for t in old_tabs:
                    tu = str(t.get("url") or "")
                    if "/404" in tu or "reason=project" in tu:
                        saw_404 = True
                    m_cur = re.search(r"/project/([0-9a-fA-F-]{36})", tu)
                    if m_cur:
                        old_proj_url = f"https://flow.google.com/project/{m_cur.group(1)}"
                        break
                if saw_404:
                    create_new = True
                    ep.project_url = ""
                    fallback_proj = ""
                else:
                    fallback_proj = old_proj_url or ep.project_url
                    if old_proj_url and not create_new:
                        ep.project_url = old_proj_url

                proj_url = "https://flow.google.com/" if create_new else (fallback_proj or "https://flow.google.com/")

                req_new = _ur.Request(f"{u}/json/new?about:blank", method="PUT")
                new_t = json.loads(_ur.urlopen(req_new, timeout=5.0).read())
                ws_target = str(new_t.get("webSocketDebuggerUrl") or "")
                new_tid = new_t.get("id")
                for old_t in old_tabs:
                    tid_o = old_t.get("id")
                    if tid_o and tid_o != new_tid:
                        try:
                            _ur.urlopen(f"{u}/json/close/{tid_o}", timeout=2.0).read()
                        except Exception:
                            pass
                time.sleep(0.3)

                if ws_target:
                    async def _clean_and_rotate() -> None:
                        async with websockets.connect(
                            ws_target, open_timeout=8, close_timeout=3, max_size=32 * 1024 * 1024
                        ) as ws:
                            await ws.send(json.dumps({"id": 1, "method": "Page.enable", "params": {}}))
                            await ws.send(json.dumps({"id": 2, "method": "Network.enable", "params": {}}))
                            await ws.send(json.dumps({"id": 3, "method": "Network.clearBrowserCache", "params": {}}))
                            await ws.send(
                                json.dumps(
                                    {
                                        "id": 900,
                                        "method": "Storage.clearDataForOrigin",
                                        "params": {
                                            "origin": "https://flow.google.com",
                                            "storageTypes": "local_storage,session_storage,indexeddb,cache_storage,file_systems,service_workers",
                                        },
                                    }
                                )
                            )
                            try:
                                ack_end = time.monotonic() + 4.0
                                while time.monotonic() < ack_end:
                                    msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=1.5))
                                    if msg.get("id") == 900:
                                        break
                            except Exception:
                                pass
                            await asyncio.sleep(0.5)

                            await ws.send(json.dumps({"id": 15, "method": "Page.navigate", "params": {"url": proj_url}}))
                            await asyncio.sleep(3.0 if create_new else 2.5)
                            await ws.send(json.dumps({"id": 16, "method": "Page.reload", "params": {"ignoreCache": True}}))
                            await asyncio.sleep(4.0 if create_new else 3.0)

                            if create_new:
                                js_new_proj = """(async () => {
                                    if (location.hostname.includes('accounts.google.com')) return 'AUTH_REQUIRED';
                                    try {
                                        for (const tb of document.querySelectorAll('button, [role="button"]')) {
                                            const ttx = (tb.innerText || tb.getAttribute('aria-label') || '').trim();
                                            if (/^(pular|skip|entendi|got it|dismiss)$/i.test(ttx)) {
                                                const tr = tb.getBoundingClientRect();
                                                if (tr.width > 0 && tr.height > 0) { tb.click(); await new Promise(r => setTimeout(r, 250)); }
                                            }
                                        }
                                    } catch {}
                                    if (location.pathname.includes('/project/')) return 'ALREADY_PROJECT';
                                    const tabs = [...document.querySelectorAll('[role="tab"]')];
                                    const projTab = tabs.find(el => /projetos|projects/i.test((el.innerText || el.getAttribute('aria-label') || '').trim()));
                                    if (projTab && projTab.getAttribute('aria-selected') !== 'true') {
                                        projTab.click();
                                        await new Promise(r => setTimeout(r, 850));
                                    }
                                    for (let t = 0; t < 12; t++) {
                                        const btns = [...document.querySelectorAll('button, a, [role="button"]')];
                                        const vis = btns.filter(el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; });
                                        const b = vis.find(el => /new project|novo projeto|create project|criar projeto/i.test((el.innerText || el.getAttribute('aria-label') || '')));
                                        if (b) { b.click(); return 'CLICKED_NEW'; }
                                        const plus = vis.find(el => {
                                            const tx = (el.innerText || '').trim();
                                            const ar = (el.getAttribute('aria-label') || '').trim();
                                            if (/enviar|upload|attach|anexar/i.test(ar)) return false;
                                            return tx === '+' || /new project|novo projeto/i.test(ar);
                                        });
                                        if (plus) { plus.click(); return 'CLICKED_PLUS'; }
                                        await new Promise(r => setTimeout(r, 300));
                                    }
                                    const links = [...document.querySelectorAll('a[href*="/project/"]')];
                                    if (links.length > 0) { links[0].click(); return 'CLICKED_EXISTING'; }
                                    return 'NO_BTN';
                                })()"""
                                got_proj = False
                                for hi in range(28):
                                    if hi in (0, 8, 16):
                                        await ws.send(
                                            json.dumps(
                                                {
                                                    "id": 44 + hi,
                                                    "method": "Runtime.evaluate",
                                                    "params": {"expression": js_new_proj, "awaitPromise": True, "returnByValue": True},
                                                }
                                            )
                                        )
                                    await asyncio.sleep(0.6)
                                    hid = 460 + hi
                                    await ws.send(
                                        json.dumps({"id": hid, "method": "Runtime.evaluate", "params": {"expression": "location.href", "returnByValue": True}})
                                    )
                                    try:
                                        while True:
                                            rh = json.loads(await asyncio.wait_for(ws.recv(), timeout=1.5))
                                            if rh.get("id") == hid:
                                                hv = str(((rh.get("result") or {}).get("result") or {}).get("value") or "")
                                                if "accounts.google.com" in hv:
                                                    ep.auth_blocked = True
                                                    got_proj = True
                                                elif "/project/" in hv:
                                                    got_proj = True
                                                break
                                    except Exception:
                                        pass
                                    if got_proj:
                                        break
                                if not got_proj and not saw_404 and fallback_proj and "/project/" in fallback_proj:
                                    await ws.send(json.dumps({"id": 495, "method": "Page.navigate", "params": {"url": fallback_proj}}))
                                    await asyncio.sleep(4.0)

                            for wi in range(28):
                                await asyncio.sleep(0.8)
                                cid = 500 + wi
                                await ws.send(
                                    json.dumps(
                                        {
                                            "id": cid,
                                            "method": "Runtime.evaluate",
                                            "params": {
                                                "expression": """(() => {
                                                    if (location.hostname.includes('accounts.google.com')) return 'AUTH_REQUIRED';
                                                    return Boolean(window.grecaptcha && window.grecaptcha.enterprise && typeof window.grecaptcha.enterprise.execute === 'function' && window.WIZ_global_data && window.WIZ_global_data.SNlM0e && location.pathname.includes('/project/'));
                                                })()""",
                                                "returnByValue": True,
                                            },
                                        }
                                    )
                                )
                                try:
                                    while True:
                                        rm = json.loads(await asyncio.wait_for(ws.recv(), timeout=1.2))
                                        if rm.get("id") == cid:
                                            val = ((rm.get("result") or {}).get("result") or {}).get("value")
                                            if val == "AUTH_REQUIRED":
                                                ep.auth_blocked = True
                                                wi = 999
                                            elif val is True:
                                                ep.auth_blocked = False
                                                wi = 999
                                            break
                                except Exception:
                                    pass
                                if wi >= 999:
                                    break

                    try:
                        asyncio.get_running_loop()
                        with ThreadPoolExecutor(max_workers=1) as ex_loop:
                            ex_loop.submit(asyncio.run, _clean_and_rotate()).result()
                    except RuntimeError:
                        asyncio.run(_clean_and_rotate())

                primary_after, _ = self._sanitize_cdp_tabs(u, max_page_tabs=1)
                if primary_after:
                    ua = str(primary_after.get("url") or "")
                    if "accounts.google.com" in ua:
                        ep.auth_blocked = True
                    m_na = re.search(r"/project/([0-9a-fA-F-]{36})", ua)
                    if m_na:
                        new_proj_url = f"https://flow.google.com/project/{m_na.group(1)}"
                        ep.project_url = new_proj_url
                        ep.consecutive_incomum = 0
                        ep.auth_blocked = False
                        ws_target = str(primary_after.get("webSocketDebuggerUrl") or ws_target)
                        regs = self._load_accounts_registry()
                        changed = False
                        for c_r in regs:
                            if self._norm_cdp(str(c_r.get("cdp_url") or ""), u) == u:
                                if c_r.get("project_url") != new_proj_url:
                                    c_r["project_url"] = new_proj_url
                                    c_r["project_id"] = m_na.group(1)
                                    changed = True
                        if changed:
                            self._save_accounts_registry(regs)

                with ep.ws_cache_lock:
                    ep.ws_url_cached = (time.time(), ws_target) if (ws_target and not ep.auth_blocked) else None
                return not ep.auth_blocked
            except Exception:
                time.sleep(2.0)
                return False
            finally:
                ep.reload_event.set()

    def _get_ws_url_cached(self, cdp_url: str, force_refresh: bool = False) -> str:
        u = self._norm_cdp(cdp_url, self.default_cdp_url)
        ep = self._get_ep(u)
        if ep.auth_blocked:
            raise RuntimeError(f"Google Flow session requires login (AUTH_REQUIRED) on {u}")
        now = time.time()
        with ep.ws_cache_lock:
            if not force_refresh and ep.ws_url_cached and (now - ep.ws_url_cached[0]) < 15.0:
                return ep.ws_url_cached[1]
            _, kept = self._sanitize_cdp_tabs(u, max_page_tabs=self.MAX_FLOW_PAGE_TABS)
            for t in kept:
                tu = str(t.get("url") or "")
                if "/edit/" in tu:
                    continue
                if ("flow.google.com/project/" in tu or ("labs.google" in tu and "/project/" in tu)) and t.get("webSocketDebuggerUrl"):
                    m_p = re.search(r"/project/([0-9a-fA-F-]{36})", tu)
                    if m_p:
                        ep.project_url = f"https://flow.google.com/project/{m_p.group(1)}"
                    ws_u = str(t["webSocketDebuggerUrl"])
                    ep.ws_url_cached = (now, ws_u)
                    return ws_u

        self.recover_session(u, force_new_project=False, _bypass_cooldown=True)
        with ep.ws_cache_lock:
            if ep.ws_url_cached and ep.ws_url_cached[1]:
                return ep.ws_url_cached[1]
        raise RuntimeError(f"No authenticated /project/ tab found on {u}")

    def _eval_js(self, js_arrow_fn: str, arg_obj: Any = None, cdp_url: str | None = None, timeout_s: float = 180.0) -> Any:
        import websockets

        u = self._norm_cdp(cdp_url, self.default_cdp_url)
        ep = self._get_ep(u)
        arg_json = json.dumps(arg_obj, ensure_ascii=False)
        core_code = self._extract_flow_core_code(self.config.extension_dir)
        expr = f"""(() => {{
            if ((!window.__zerumCandidateCoreV1 || window.__zerumCandidateCoreV1.v !== '0.5.4-clean' || window.__zerumCandidateCoreV1.maxVideoBatch !== 23) && {json.dumps(bool(core_code))}) {{
                try {{ {core_code} }} catch (e) {{}}
            }}
            return ({js_arrow_fn})({arg_json});
        }})()"""

        for att in range(3):
            try:
                ep.reload_event.wait(timeout=35.0)
                ws_url = self._get_ws_url_cached(u, force_refresh=(att > 0))
                with ep.ws_sem:
                    ep.active_ws_count += 1
                    self._write_telemetry()
                    try:
                        async def _run_ws() -> Any:
                            async with websockets.connect(
                                ws_url,
                                max_size=64 * 1024 * 1024,
                                open_timeout=15,
                                close_timeout=5,
                                ping_interval=None,
                            ) as ws:
                                req_id = int((time.time() * 1000) % 100000000) + threading.get_ident() % 10000
                                await ws.send(
                                    json.dumps(
                                        {
                                            "id": req_id,
                                            "method": "Runtime.evaluate",
                                            "params": {
                                                "expression": expr,
                                                "awaitPromise": True,
                                                "returnByValue": True,
                                            },
                                        }
                                    )
                                )
                                while True:
                                    raw_msg = await asyncio.wait_for(ws.recv(), timeout=timeout_s)
                                    msg = json.loads(raw_msg)
                                    if msg.get("id") == req_id:
                                        return ((msg.get("result") or {}).get("result") or {}).get("value")

                        try:
                            asyncio.get_running_loop()
                            with ThreadPoolExecutor(max_workers=1) as ex_ws:
                                val = ex_ws.submit(asyncio.run, _run_ws()).result()
                        except RuntimeError:
                            val = asyncio.run(_run_ws())
                        if val is not None:
                            return val
                    finally:
                        ep.active_ws_count = max(0, ep.active_ws_count - 1)
                        self._write_telemetry()
            except Exception:
                time.sleep(0.8)
        return {"ok": False, "erro": "FALHA_WS_EVAL", "cdp_url": u}

    def get_account_status(self, cdp_url: str | None = None) -> dict[str, Any]:
        """Inspect account email, project ID, credits, and `catalogo()` low_priority support."""
        u = self._norm_cdp(cdp_url, self.default_cdp_url)
        ep = self._get_ep(u)
        res = self._eval_js(
            """async () => {
                const c = window.__zerumCandidateCoreV1;
                if (!c) return { ok: false, erro: 'CORE_NAO_INJETADO' };
                const info = c.info();
                const cred = await c.credito(info.projeto);
                const cat = await c.catalogo(info.projeto);
                const catImg = await c.catalogoImagem(info.projeto);
                return {
                    ok: true,
                    version: c.v || '',
                    info,
                    credits: cred.creditos,
                    videoModels: (cat.models || []).map(m => ({ key: m.key, displayName: m.displayName, costs: m.costs, duration: m.duration })),
                    imageModels: (catImg.models || []).map(m => ({ key: m.key, displayName: m.displayName })),
                };
            }""",
            cdp_url=u,
            timeout_s=45.0,
        )
        if isinstance(res, dict) and res.get("ok"):
            res["cdp_url"] = u
            info_d = res.get("info") or {}
            if info_d.get("email"):
                ep.email = str(info_d["email"])
            if info_d.get("projeto"):
                ep.project_url = f"https://flow.google.com/project/{info_d['projeto']}"
            if res.get("credits") is not None:
                try:
                    ep.creditos_cache = int(res["credits"])
                except Exception:
                    pass
            # Capability auto-discovery via catalogo(): non-Ultra accounts have costs["3"] == null on low_priority
            v_models = res.get("videoModels") or []
            for m in v_models:
                m_key = str(m.get("key") or "").strip()
                if m_key:
                    ep.model_costs_cache[m_key] = dict(m.get("costs") or {})
            lp_models = [
                m
                for m in v_models
                if "low_priority" in str(m.get("key") or "") or "lite" in str(m.get("key") or "")
            ]
            supports_lp = False
            for m in lp_models:
                costs = m.get("costs") or {}
                if costs.get("3") == 0 or costs.get(3) == 0:
                    supports_lp = True
                    break
            if v_models:
                ep.supports_video_lp = supports_lp
                ep.supports_video_checked_ts = time.time()
            res["supports_video_lp"] = ep.supports_video_lp
            res["supports_interpolation_lp"] = self.is_model_zero_credit("veo_3_1_interpolation_lite_low_priority", u, probe_if_missing=False)
        return res if isinstance(res, dict) else {"ok": False, "cdp_url": u, "erro": "STATUS_FAILED"}

    def is_model_zero_credit(self, model_key: str, cdp_url: str | None = None, *, probe_if_missing: bool = True) -> bool:
        """Verify via live `catalogo()` that `model_key` has `costs['3'] == 0` (0 credits)."""
        u = self._norm_cdp(cdp_url, self.default_cdp_url)
        ep = self._get_ep(u)
        if probe_if_missing and model_key not in ep.model_costs_cache:
            try:
                self.get_account_status(u)
            except Exception:
                pass
        costs = ep.model_costs_cache.get(model_key)
        if costs is None:
            return False
        c3 = costs.get("3", costs.get(3))
        return c3 == 0

    def assert_zero_credit_model(self, model_key: str, cdp_url: str | None = None, *, allow_paid: bool = False) -> None:
        """Hard pre-flight zero-credit guard: refuses to dispatch paid video models."""
        if allow_paid:
            return
        if "low_priority" not in str(model_key or ""):
            raise RuntimeError(f"PAID_MODEL_BLOCKED_ZERO_CREDIT_GUARD: '{model_key}' is not a 0-credit low_priority model")
        u = self._norm_cdp(cdp_url, self.default_cdp_url)
        if not self.is_model_zero_credit(model_key, u, probe_if_missing=True):
            raise RuntimeError(f"PAID_MODEL_BLOCKED_ZERO_CREDIT_GUARD: catalogo() did not confirm costs['3']==0 for '{model_key}' on {u}")

    def health(self) -> dict[str, Any]:
        """Return non-blocking overview of discovered endpoints without failing when offline."""
        eps = self.discover_endpoints(force_scan=True)
        details: list[dict[str, Any]] = []
        for u in eps:
            try:
                details.append(self.get_account_status(u))
            except Exception as exc:
                details.append({"ok": False, "cdp_url": u, "erro": str(exc)})
        return {
            "ok": any(d.get("ok") for d in details),
            "endpoint_count": len(eps),
            "endpoints": details,
        }

    @staticmethod
    def _normalize_9x16_borderless(fpath: Path) -> None:
        if fpath.suffix.lower() not in (".jpg", ".jpeg", ".png") or not fpath.exists():
            return
        try:
            import cv2
            import numpy as np

            raw_buf = np.fromfile(str(fpath), dtype=np.uint8)
            im = cv2.imdecode(raw_buf, cv2.IMREAD_COLOR) if raw_buf.size > 0 else None
            if im is None:
                return
            h, w = im.shape[:2]
            gray = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
            t = b = l = r = 0
            while t < int(h * 0.18) and np.percentile(gray[t, :], 92) < 32:
                t += 1
            while b < int(h * 0.18) and np.percentile(gray[h - 1 - b, :], 92) < 32:
                b += 1
            while l < int(w * 0.18) and np.percentile(gray[:, l], 92) < 32:
                l += 1
            while r < int(w * 0.18) and np.percentile(gray[:, w - 1 - r], 92) < 32:
                r += 1
            if max(t, b, l, r) > 0:
                pad_l = min(l + 2, int(w * 0.20)) if l > 0 else 0
                pad_r = min(r + 2, int(w * 0.20)) if r > 0 else 0
                pad_t = min(t + 2, int(h * 0.20)) if t > 0 else 0
                pad_b = min(b + 2, int(h * 0.20)) if b > 0 else 0
                im = im[pad_t : h - pad_b, pad_l : w - pad_r]
                h, w = im.shape[:2]
            target_ratio = 9.0 / 16.0
            cur_ratio = w / float(max(1, h))
            if abs(cur_ratio - target_ratio) > 0.001 or max(t, b, l, r) > 0:
                if cur_ratio < target_ratio:
                    new_h = int(round(w / target_ratio))
                    y0 = max(0, (h - new_h) // 2)
                    im = im[y0 : y0 + new_h, :]
                elif cur_ratio > target_ratio:
                    new_w = int(round(h * target_ratio))
                    x0 = max(0, (w - new_w) // 2)
                    im = im[:, x0 : x0 + new_w]
                im = cv2.resize(im, (720, 1280), interpolation=cv2.INTER_LANCZOS4)
                ok_enc, enc_buf = cv2.imencode(".jpg", im, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
                if ok_enc:
                    fpath.write_bytes(enc_buf.tobytes())
        except Exception:
            pass

    def _upload_direct(self, fpath: Path, u: str, allow_failover: bool = False) -> dict[str, Any]:
        self._normalize_9x16_borderless(fpath)
        mime, _ = mimetypes.guess_type(str(fpath))
        mime = mime or "image/jpeg"
        b64 = base64.b64encode(fpath.read_bytes()).decode("ascii")
        res: Any = {"ok": False, "erro": "FALHA_UPLOAD"}
        ep = self._get_ep(u)
        cd_s = max(5.0, self.config.upload_cooldown_s)

        for att in range(3):
            self._pace_dispatch(5.2, u)
            res = self._eval_js(
                """async ({ b64, mime, nome }) => {
                    const c = window.__zerumCandidateCoreV1;
                    if (!c) return { ok: false, erro: 'CORE_NAO_INJETADO' };
                    const info = c.info();
                    return await c.subir(b64, mime, nome, info.projeto);
                }""",
                {"b64": b64, "mime": mime, "nome": fpath.name},
                cdp_url=u,
                timeout_s=90.0,
            )
            if isinstance(res, dict) and res.get("ok") and res.get("mediaId"):
                ep.upload_blocked_until = 0.0
                ep.consecutive_incomum = 0
                res["cdp_url"] = u
                self._register_media([str(res["mediaId"])], u, source_file=fpath)
                return res

            is_th = self._is_throttled(res)
            is_inc = self._is_unusual(res)
            now = time.time()
            if is_th:
                ep.upload_blocked_until = now + cd_s
                ep.last_event = f"maseQ THROTTLED ({int(cd_s)}s)"
            elif is_inc:
                ep.last_event = "maseQ INCOMUM -> storage clear + reload"
                self.recover_session(u, force_new_project=(att >= 1), _bypass_cooldown=True)
                if not allow_failover and att < 2:
                    time.sleep(2.0)
                    continue

            if (is_th or is_inc) and allow_failover:
                others = self._healthy_endpoints(exclude_u=u, for_upload=True)
                if others:
                    u = others[next(self._rr_counter) % len(others)]
                    ep = self._get_ep(u)
                    time.sleep(0.4)
                    continue
            if is_th and att < 2:
                time.sleep(8.0 + att * 4.0)
                continue
            break
        if isinstance(res, dict):
            res["cdp_url"] = u
            if res.get("mediaId"):
                self._register_media([str(res["mediaId"])], u, source_file=fpath)
        return res

    def upload_media(self, file_path: str | Path, cdp_url: str | None = None) -> dict[str, Any]:
        fpath = Path(file_path)
        if not fpath.exists():
            return {"ok": False, "erro": f"File not found: {fpath}"}
        auto_route = (not cdp_url) or (self._norm_cdp(cdp_url, self.default_cdp_url) == self.default_cdp_url)
        u = self._resolve_effective_cdp(cdp_url)
        rp = fpath.resolve()
        proj_u = self._get_ep(u).project_url
        cache_key = (str(rp), rp.stat().st_mtime_ns, f"{u}::{proj_u}")
        with self._media_lock:
            cached = self._file_upload_cache.get(cache_key)
        if cached:
            return {"ok": True, "mediaId": cached, "cdp_url": u, "cached": True}

        res = self._upload_direct(rp, u, allow_failover=auto_route)
        if isinstance(res, dict) and res.get("ok") and res.get("mediaId"):
            uf = str(res.get("cdp_url") or u)
            pf = self._get_ep(uf).project_url
            with self._media_lock:
                self._file_upload_cache[(str(rp), rp.stat().st_mtime_ns, f"{uf}::{pf}")] = str(res["mediaId"])
        return res

    def generate_image(
        self,
        prompt: str,
        refs: list[str] | None = None,
        model: str | None = None,
        aspect: int = 2,
        cdp_url: str | None = None,
    ) -> dict[str, Any]:
        model_req = model or self.config.default_image_model
        u = self._resolve_effective_cdp(cdp_url, role="images_only")
        ep = self._get_ep(u)
        refs_local = [self._ensure_ref_on_endpoint(r, u) for r in (refs or []) if r]
        candidates = []
        for m in (model_req, "BELUGA", "BELUGA_THINKING_MED", "HARBOR_SEAL", "GEM_PIX_2"):
            if m not in candidates and m not in ep.quota_imagem_esgotada:
                candidates.append(m)
        if not candidates:
            candidates = ["BELUGA", "BELUGA_THINKING_MED", "HARBOR_SEAL", "GEM_PIX_2"]

        res: Any = None
        for _ in range(4):
            self._pace_dispatch(4.0, u)
            res = self._eval_js(
                """async ({ prompt, refs, aspecto, modelos }) => {
                    const c = window.__zerumCandidateCoreV1;
                    if (!c) return { ok: false, erro: 'CORE_NAO_INJETADO' };
                    const info = c.info();
                    let ultimo = null;
                    const esgotados = [];
                    for (let mi = 0; mi < modelos.length; mi++) {
                        const mod = modelos[mi];
                        if (mi > 0) await new Promise(rs => setTimeout(rs, 4100));
                        const r = await c.imagem({ prompt, refs: refs || [], aspecto: aspecto || 2, modelo: mod, proj: info.projeto });
                        ultimo = { ...r, modeloUsado: mod, esgotados };
                        if (r && r.ok && (r.mediaId || (Array.isArray(r.cands) && r.cands.length > 0))) return ultimo;
                        if (r && (r.erro === 'INCOMUM' || r.erro === 'TRAFEGO')) break;
                        if (r && String(r.erro || '').includes('DAILY_QUOTA_REACHED')) esgotados.push(mod);
                    }
                    return ultimo || { ok: false, erro: 'NENHUM_MODELO_IMAGEM_ACEITO', esgotados };
                }""",
                {"prompt": prompt, "refs": refs_local, "aspecto": aspect, "modelos": candidates},
                cdp_url=u,
                timeout_s=180.0,
            )
            if self._is_throttled(res):
                others = self._healthy_endpoints(exclude_u=u)
                if others:
                    u = others[next(self._rr_counter) % len(others)]
                    ep = self._get_ep(u)
                    refs_local = [self._ensure_ref_on_endpoint(r, u) for r in (refs or []) if r]
                    time.sleep(0.4)
                    continue
                time.sleep(8.0)
                continue
            if isinstance(res, dict) and not res.get("ok") and self._is_unusual(res):
                ep.consecutive_incomum += 1
                new_proj = ep.consecutive_incomum >= 2
                ep.cooldown_until = time.time() + 18.0
                others = self._healthy_endpoints(exclude_u=u)
                if others:
                    threading.Thread(target=self.recover_session, args=(u, new_proj), daemon=True).start()
                    u = others[next(self._rr_counter) % len(others)]
                    ep = self._get_ep(u)
                    refs_local = [self._ensure_ref_on_endpoint(r, u) for r in (refs or []) if r]
                    time.sleep(0.5)
                    continue
                self.recover_session(u, force_new_project=new_proj)
                refs_local = [self._ensure_ref_on_endpoint(r, u) for r in (refs or []) if r]
                continue
            break

        if isinstance(res, dict):
            res["cdp_url"] = u
            if res.get("ok"):
                ep.img_ok_count += 1
                ep.consecutive_incomum = 0
                ep.last_event = f"Image {res.get('modeloUsado', model_req)} OK"
            for m_e in res.get("esgotados") or []:
                ep.quota_imagem_esgotada.add(str(m_e))
            cands = list(res.get("cands") or [])
            if res.get("mediaId") and res["mediaId"] not in cands:
                cands.insert(0, res["mediaId"])
            res["cands"] = cands
            self._register_media(cands, u)
        return res or {"ok": False, "erro": "IMAGE_FAILED"}

    def generate_image_batch(
        self,
        items: list[dict[str, Any]],
        model: str | None = None,
        aspect: int = 2,
        cdp_url: str | None = None,
    ) -> dict[str, Any]:
        model_req = model or self.config.default_image_model
        u = self._resolve_effective_cdp(cdp_url, role="images_only")
        ep = self._get_ep(u)
        candidates = []
        for m in (model_req, "BELUGA", "BELUGA_THINKING_MED", "HARBOR_SEAL", "GEM_PIX_2"):
            if m not in candidates and m not in ep.quota_imagem_esgotada:
                candidates.append(m)
        items_local = []
        for it in items:
            it_c = dict(it)
            if it_c.get("refs"):
                it_c["refs"] = [self._ensure_ref_on_endpoint(r, u) for r in it_c["refs"] if r]
            items_local.append(it_c)

        res: Any = None
        for _ in range(4):
            self._pace_dispatch(4.0, u)
            res = self._eval_js(
                """async ({ itens, aspecto, modelos }) => {
                    const c = window.__zerumCandidateCoreV1;
                    if (!c || typeof c.imagemLote !== 'function') return { ok: false, erro: 'CORE_NAO_INJETADO' };
                    const info = c.info();
                    let ultimo = null;
                    for (let mi = 0; mi < modelos.length; mi++) {
                        const mod = modelos[mi];
                        if (mi > 0) await new Promise(rs => setTimeout(rs, 4100));
                        const batchIn = itens.map(it => ({
                            prompt: it.prompt,
                            refs: it.refs || [],
                            aspecto: it.aspecto || aspecto || 2,
                            modelo: (mi === 0 && it.modelo) ? it.modelo : mod,
                        }));
                        const r = await c.imagemLote(batchIn, info.projeto);
                        ultimo = { ...r, modeloUsado: mod };
                        if (r && r.ok && Array.isArray(r.items) && r.items.length === itens.length) return ultimo;
                        if (r && (r.erro === 'INCOMUM' || r.erro === 'TRAFEGO')) break;
                    }
                    return ultimo || { ok: false, erro: 'FALHA_IMAGEM_LOTE' };
                }""",
                {"itens": items_local, "aspecto": aspect, "modelos": candidates},
                cdp_url=u,
                timeout_s=180.0,
            )
            if isinstance(res, dict) and not res.get("ok") and self._is_unusual(res):
                ep.consecutive_incomum += 1
                self.recover_session(u, force_new_project=(ep.consecutive_incomum >= 2))
                time.sleep(2.0)
                continue
            break
        if isinstance(res, dict):
            res["cdp_url"] = u
            for it_r in res.get("items") or []:
                if isinstance(it_r, dict):
                    it_r["cdp_url"] = u
                    c_ids = list(it_r.get("cands") or ([it_r["mediaId"]] if it_r.get("mediaId") else []))
                    self._register_media([str(x) for x in c_ids if x], u)
        return res or {"ok": False, "erro": "FALHA_IMAGEM_LOTE", "cdp_url": u}

    def generate_video(
        self,
        prompt: str,
        first_frame_id: str | None = None,
        last_frame_id: str | None = None,
        refs: list[str] | None = None,
        model: str | None = None,
        kind: str = "i2v",
        aspect: int = 1,
        cdp_url: str | None = None,
    ) -> dict[str, Any]:
        model_req = model or self.config.default_video_model
        is_lp = "low_priority" in model_req
        require_omni = bool(model_req.startswith(("macaron_cookie_", "abra_", "omni_")))

        if cdp_url is None and not getattr(self._thread_local, "pinned_cdp_url", None):
            u = self.choose_endpoint(for_video_lp=is_lp, require_omni=require_omni, min_credits=24)
        else:
            u = self._resolve_effective_cdp(
                cdp_url,
                owner_hint_ids=[first_frame_id or "", *((refs or [])[:1])],
                for_video_lp=is_lp,
            )
        ep = self._get_ep(u)

        ff_local = self._ensure_ref_on_endpoint(first_frame_id, u) if first_frame_id else None
        lf_local = self._ensure_ref_on_endpoint(last_frame_id, u) if last_frame_id else None
        refs_local = [self._ensure_ref_on_endpoint(r, u) for r in (refs or []) if r]

        if ff_local and lf_local:
            kind = "interpolation"
            refs_local = []
        elif kind == "i2v" and not ff_local:
            kind = "r2v" if refs_local else "t2v"

        if kind == "interpolation":
            mod_list = [model_req.replace("_i2v_", "_interpolation_"), "veo_3_1_interpolation_lite_low_priority"]
        elif kind == "t2v":
            mod_list = [model_req.replace("_i2v_", "_t2v_"), "veo_3_1_t2v_lite_low_priority"]
        elif kind == "r2v":
            mod_list = [model_req.replace("_i2v_", "_r2v_"), "veo_3_1_r2v_lite_low_priority"]
        else:
            mod_list = [model_req]
        mod_list = list(dict.fromkeys(mod_list))
        if not require_omni:
            self.assert_zero_credit_model(mod_list[0], u, allow_paid=False)

        res: Any = None
        for att in range(5):
            self._pace_dispatch(1.45, u)
            res = self._eval_js(
                """async ({ tipo, prompt, refs, img, imgFim, modelos, aspecto }) => {
                    const c = window.__zerumCandidateCoreV1;
                    if (!c) return { ok: false, erro: 'CORE_NAO_INJETADO' };
                    const info = c.info();
                    let ultimo = null;
                    for (const mod of modelos) {
                        const r = await c.video({
                            tipo,
                            prompt,
                            refs: refs || [],
                            img: img || undefined,
                            imgFim: imgFim || undefined,
                            modelo: mod,
                            aspecto: aspecto || 1,
                            proj: info.projeto,
                        });
                        ultimo = { ...r, modeloUsado: mod };
                        if (r && r.ok && Array.isArray(r.cands) && r.cands.length > 0) return ultimo;
                        if (r && (r.erro === 'INCOMUM' || r.erro === 'TRAFEGO')) break;
                    }
                    return ultimo || { ok: false, erro: 'NENHUM_MODELO_VIDEO_ACEITO' };
                }""",
                {
                    "tipo": kind,
                    "prompt": prompt,
                    "refs": refs_local,
                    "img": ff_local,
                    "imgFim": lf_local,
                    "modelos": mod_list,
                    "aspecto": aspect,
                },
                cdp_url=u,
                timeout_s=120.0,
            )

            has_cands = isinstance(res, dict) and res.get("ok") and bool(res.get("cands"))
            if has_cands:
                break

            is_th = self._is_throttled(res)
            is_inc = (not has_cands) and (not is_th) and (
                not isinstance(res, dict) or self._is_unusual(res) or res.get("erro") in ("FALHA_WS_EVAL", "SEM_RECAPTCHA_EXEC", "")
            )
            now = time.time()
            others = self._healthy_endpoints(exclude_u=u, for_video_lp=is_lp, require_omni=require_omni)
            if is_th:
                ep.last_event = "THROTTLED -> failover/wait"
            elif is_inc:
                ep.consecutive_video_incomum += 1
                ep.cooldown_until = now + 18.0
                if ep.consecutive_video_incomum >= 2:
                    quar_s = max(60.0, self.config.video_block_quarantine_min * 60.0)
                    ep.video_blocked_until = now + quar_s
                    if not others:
                        ep.last_event = f"INCOMUM quarantine ({int(quar_s // 60)}m) — stopping retries"
                        break
                    threading.Thread(target=self.recover_session, args=(u, True), daemon=True).start()
                elif not others:
                    self.recover_session(u, force_new_project=True)
                    ff_local = self._ensure_ref_on_endpoint(first_frame_id, u) if first_frame_id else None
                    lf_local = self._ensure_ref_on_endpoint(last_frame_id, u) if last_frame_id else None
                    refs_local = [self._ensure_ref_on_endpoint(r, u) for r in (refs or []) if r]
                    time.sleep(3.5 + att * 1.5)
                    continue
                else:
                    threading.Thread(target=self.recover_session, args=(u, False), daemon=True).start()

            if others:
                u = others[next(self._rr_counter) % len(others)]
                ep = self._get_ep(u)
                ff_local = self._ensure_ref_on_endpoint(first_frame_id, u) if first_frame_id else None
                lf_local = self._ensure_ref_on_endpoint(last_frame_id, u) if last_frame_id else None
                refs_local = [self._ensure_ref_on_endpoint(r, u) for r in (refs or []) if r]
                time.sleep(0.5)
                continue
            time.sleep(10.0 if is_th else 3.5)

        if isinstance(res, dict):
            res["cdp_url"] = u
            if res.get("ok"):
                ep.vid_ok_count += 1
                ep.consecutive_incomum = 0
                ep.consecutive_video_incomum = 0
                ep.video_blocked_until = 0.0
                ep.last_event = f"Video {res.get('modeloUsado', model_req)} dispatched"
            cands = list(res.get("cands") or [])
            res["cands"] = cands
            self._register_media(cands, u)
        return res or {"ok": False, "erro": "VIDEO_FAILED", "cdp_url": u}

    def generate_video_batch(
        self,
        items: list[dict[str, Any]],
        model: str | None = None,
        aspect: int = 1,
        cdp_url: str | None = None,
        chunk_max: int | None = None,
    ) -> dict[str, Any]:
        if not items:
            return {"ok": False, "items": [], "erro": "LOTE_VAZIO"}
        model_req = model or self.config.default_video_model
        chunk_sz = min(23, max(1, int(chunk_max or self.config.video_chunk_max or 4)))

        def _dispatch_chunk(sub: list[dict[str, Any]], target_u: str) -> dict[str, Any]:
            is_lp = "low_priority" in model_req
            hint_ids = [str(it.get("img") or it.get("first_frame_id") or "") for it in sub if (it.get("img") or it.get("first_frame_id"))]
            u = self._resolve_effective_cdp(target_u, owner_hint_ids=hint_ids, for_video_lp=is_lp)
            sub_local = []
            checked_models: set[str] = set()
            for it in sub:
                it_c = dict(it)
                raw_img = it_c.get("img") or it_c.get("first_frame_id")
                raw_fim = it_c.get("imgFim") or it_c.get("last_frame_id")
                if raw_img:
                    it_c["img"] = self._ensure_ref_on_endpoint(str(raw_img), u)
                if raw_fim:
                    it_c["imgFim"] = self._ensure_ref_on_endpoint(str(raw_fim), u)
                eff_mod = str(it_c.get("modelo") or model_req)
                if it_c.get("img") and it_c.get("imgFim") and "_i2v_" in eff_mod:
                    eff_mod = eff_mod.replace("_i2v_", "_interpolation_")
                it_c["modelo"] = eff_mod
                if eff_mod not in checked_models:
                    self.assert_zero_credit_model(eff_mod, u, allow_paid=False)
                    checked_models.add(eff_mod)
                sub_local.append(it_c)

            res: Any = None
            for att in range(4):
                self._pace_dispatch(4.1, u)
                res = self._eval_js(
                    """async ({ itens, aspecto, modelo, chunkSz }) => {
                        const c = window.__zerumCandidateCoreV1;
                        if (!c || typeof c.videoLote !== 'function') return { ok: false, erro: 'CORE_NAO_INJETADO' };
                        const info = c.info();
                        const batchIn = itens.map(it => ({
                            prompt: it.prompt,
                            img: it.img || it.first_frame_id,
                            imgFim: it.imgFim || it.last_frame_id || undefined,
                            refs: (it.imgFim || it.last_frame_id) ? [] : (it.refs || []),
                            modelo: it.modelo || modelo,
                            aspecto: it.aspecto || aspecto || 1,
                        }));
                        return await c.videoLote(batchIn, info.projeto, chunkSz);
                    }""",
                    {"itens": sub_local, "aspecto": aspect, "modelo": model_req, "chunkSz": chunk_sz},
                    cdp_url=u,
                    timeout_s=240.0,
                )
                if isinstance(res, dict) and res.get("ok"):
                    ep_ok = self._get_ep(u)
                    ep_ok.consecutive_incomum = 0
                    ep_ok.consecutive_video_incomum = 0
                    ep_ok.video_blocked_until = 0.0
                    break
                others = self._healthy_endpoints(exclude_u=u, for_video_lp=is_lp)
                if self._is_throttled(res):
                    if others:
                        u = others[next(self._rr_counter) % len(others)]
                        sub_local = [
                            {**it, "img": self._ensure_ref_on_endpoint(str(it.get("img") or it.get("first_frame_id") or ""), u)}
                            if (it.get("img") or it.get("first_frame_id"))
                            else dict(it)
                            for it in sub
                        ]
                        continue
                    time.sleep(10.0)
                    continue
                if isinstance(res, dict) and not res.get("ok") and self._is_unusual(res):
                    ep = self._get_ep(u)
                    ep.consecutive_video_incomum += 1
                    ep.cooldown_until = time.time() + 18.0
                    if others:
                        threading.Thread(target=self.recover_session, args=(u, ep.consecutive_video_incomum >= 2, True), daemon=True).start()
                        u = others[next(self._rr_counter) % len(others)]
                        sub_local = [
                            {**it, "img": self._ensure_ref_on_endpoint(str(it.get("img") or it.get("first_frame_id") or ""), u)}
                            if (it.get("img") or it.get("first_frame_id"))
                            else dict(it)
                            for it in sub
                        ]
                        continue
                    if att >= 1:
                        ep.video_blocked_until = time.time() + max(60.0, self.config.video_block_quarantine_min * 60.0)
                        break
                    self.recover_session(u, force_new_project=True, _bypass_cooldown=True)
                    time.sleep(12.0)
                    continue
                break

            if not isinstance(res, dict):
                res = {"ok": False, "items": []}
            res["cdp_url"] = u
            for it_r in res.get("items") or []:
                if isinstance(it_r, dict):
                    it_r["cdp_url"] = u
                    c_ids = list(it_r.get("cands") or ([it_r["mediaId"]] if it_r.get("mediaId") else []))
                    self._register_media([str(x) for x in c_ids if x], u)
            return res

        chunks = [items[i : i + chunk_sz] for i in range(0, len(items), chunk_sz)]
        if len(chunks) == 1:
            return _dispatch_chunk(chunks[0], cdp_url or self.default_cdp_url)

        results: dict[int, list[dict[str, Any]]] = {}
        with ThreadPoolExecutor(max_workers=min(8, len(chunks))) as ex:
            futs = {ex.submit(_dispatch_chunk, sub, cdp_url or self.default_cdp_url): idx for idx, sub in enumerate(chunks)}
            for fut in futs:
                idx = futs[fut]
                r_sub = fut.result()
                results[idx] = list(r_sub.get("items") or [])
        all_items: list[dict[str, Any]] = []
        for idx in range(len(chunks)):
            all_items.extend(results.get(idx, []))
        ok_all = len(all_items) == len(items) and all(bool(x.get("cands")) for x in all_items)
        return {"ok": ok_all, "items": all_items, "total_takes": len(all_items)}

    def _poll_video_coalesced(self, ids: list[str], cdp_url: str, min_interval_s: float = 2.4) -> dict[str, Any]:
        u = self._norm_cdp(cdp_url, self.default_cdp_url)
        ep = self._get_ep(u)
        with ep.poll_cond:
            for cid in ids:
                ep.active_video_poll_ids.add(cid)
            for cid in ids:
                st = ep.last_video_poll_status.get(cid)
                if st and (st.get("pronto") or st.get("falhou")):
                    return {k: ep.last_video_poll_status.get(k, {}) for k in ids}
            if ep.video_poller_busy:
                ep.poll_cond.wait(timeout=4.0)
                return {k: ep.last_video_poll_status.get(k, {}) for k in ids}
            now = time.time()
            wait_s = (ep.last_video_poll_ts + min_interval_s) - now
            if wait_s > 0:
                ep.poll_cond.wait(timeout=wait_s)
                if (time.time() - ep.last_video_poll_ts) < (min_interval_s * 0.8):
                    return {k: ep.last_video_poll_status.get(k, {}) for k in ids}
            ep.video_poller_busy = True
            all_ids = list(ep.active_video_poll_ids)
            with self._media_lock:
                proj_by_id: dict[str, str] = {}
                for cid in all_ids:
                    pu = self._media_owner_cdp.get(f"{cid}::proj") or ""
                    m_pid = re.search(r"/project/([0-9a-fA-F-]{36})", pu)
                    if m_pid:
                        proj_by_id[cid] = m_pid.group(1)
        try:
            statuses = self._eval_js(
                """async ({ ids, projById }) => {
                    const c = window.__zerumCandidateCoreV1;
                    if (!c) return { erro: 'CORE_NAO_INJETADO' };
                    const curProj = c.info().projeto;
                    const byProj = {};
                    for (const id of ids) {
                        const p = (projById && projById[id]) || curProj;
                        if (!byProj[p]) byProj[p] = [];
                        byProj[p].push({ id, tipo: 'video' });
                    }
                    const merged = {};
                    for (const [p, grp] of Object.entries(byProj)) {
                        const part = await c.status(grp, p);
                        if (part && typeof part === 'object') Object.assign(merged, part);
                    }
                    return merged;
                }""",
                {"ids": all_ids, "projById": proj_by_id},
                cdp_url=u,
                timeout_s=45.0,
            )
        except Exception:
            statuses = {}

        with ep.poll_cond:
            ep.last_video_poll_ts = time.time()
            ep.video_poller_busy = False
            if isinstance(statuses, dict):
                for k, v in statuses.items():
                    if isinstance(v, dict):
                        ep.last_video_poll_status[k] = v
                        if v.get("pronto") or v.get("falhou") or v.get("sumiu"):
                            ep.active_video_poll_ids.discard(k)
            ep.poll_cond.notify_all()
            return {k: ep.last_video_poll_status.get(k, {}) for k in ids}

    def poll_media(
        self,
        candidates: list[str] | dict[str, Any],
        kind: str = "video",
        dest_path: str | Path | None = None,
        timeout_s: int = 600,
        poll_interval_s: float = 4.0,
        cdp_url: str | None = None,
    ) -> dict[str, Any]:
        direct_url = ""
        direct_mid = ""
        dict_cdp = ""
        if isinstance(candidates, dict):
            direct_url = str(candidates.get("url") or "")
            direct_mid = str(candidates.get("mediaId") or "")
            dict_cdp = str(candidates.get("cdp_url") or "")
            ids = [
                cid
                for cid in (candidates.get("cands") or candidates.get("candidatos") or ([direct_mid] if direct_mid else []))
                if cid
            ]
        else:
            ids = [cid for cid in (candidates or []) if cid]

        if not ids and not direct_url:
            return {"ok": False, "erro": "SEM_CANDIDATOS_UUID"}

        u = self._norm_cdp(dict_cdp, self.default_cdp_url) if dict_cdp else self._resolve_effective_cdp(cdp_url, owner_hint_ids=ids)
        ep = self._get_ep(u)

        def _download_outside_lock(url_dl: str, dest: Path) -> bool:
            dest.parent.mkdir(parents=True, exist_ok=True)
            for _ in range(3):
                try:
                    import ssl as _ssl

                    ctx_ssl = _ssl._create_unverified_context()
                    req = _ur.Request(url_dl, headers={"User-Agent": "Mozilla/5.0"})
                    with _ur.urlopen(req, timeout=45, context=ctx_ssl) as r_dl:
                        if r_dl.status == 200:
                            dest.write_bytes(r_dl.read())
                            if dest.exists() and dest.stat().st_size > 1000:
                                if kind in ("image", "imagem"):
                                    self._normalize_9x16_borderless(dest)
                                return True
                except Exception:
                    pass
                try:
                    dl_b64 = self._eval_js(
                        """async ({ u }) => {
                            const c = window.__zerumCandidateCoreV1;
                            if (c && typeof c.baixarBase64 === 'function') return await c.baixarBase64(u);
                            return { ok: false };
                        }""",
                        {"u": url_dl},
                        cdp_url=u,
                        timeout_s=60.0,
                    )
                    if isinstance(dl_b64, dict) and dl_b64.get("ok") and (dl_b64.get("b64") or dl_b64.get("base64")):
                        raw_b64 = dl_b64.get("b64") or dl_b64.get("base64")
                        dest.write_bytes(base64.b64decode(raw_b64))
                        if dest.exists() and dest.stat().st_size > 1000:
                            if kind in ("image", "imagem"):
                                self._normalize_9x16_borderless(dest)
                            return True
                except Exception:
                    pass
            return False

        if direct_url and direct_mid:
            out: dict[str, Any] = {"ok": True, "mediaId": direct_mid, "url": direct_url, "cdp_url": u, "status": {"pronto": True}}
            if dest_path:
                dest = Path(dest_path)
                if _download_outside_lock(direct_url, dest):
                    out["arquivo"] = str(dest)
                    out["tamanho_bytes"] = dest.stat().st_size
                    self._register_media([direct_mid], u, source_file=dest)
                    return out
            else:
                self._register_media([direct_mid], u)
                return out

        deadline = time.time() + timeout_s
        while time.time() < deadline:
            if kind == "video":
                statuses = self._poll_video_coalesced(ids, cdp_url=u, min_interval_s=min(2.5, poll_interval_s))
            else:
                tipo_js = "image" if str(kind).lower() in ("imagem", "image") else str(kind or "video")
                statuses = self._eval_js(
                    """async ({ ids, tipo }) => {
                        const c = window.__zerumCandidateCoreV1;
                        if (!c) return { erro: 'CORE_NAO_INJETADO' };
                        const info = c.info();
                        return await c.status(ids.map(id => ({ id, tipo })), info.projeto);
                    }""",
                    {"ids": ids, "tipo": tipo_js},
                    cdp_url=u,
                    timeout_s=45.0,
                )

            for cid in ids:
                st = (statuses or {}).get(cid) or {}
                if st.get("pronto") and st.get("url"):
                    with ep.poll_cond:
                        for clean_id in ids:
                            ep.active_video_poll_ids.discard(clean_id)
                    url = st["url"]
                    m_uid = re.search(r"/(?:image|video)/([0-9a-fA-F-]{36})", str(url))
                    real_mid = m_uid.group(1) if m_uid else cid
                    out = {"ok": True, "mediaId": real_mid, "workflowId": cid, "url": url, "cdp_url": u, "status": st}
                    if dest_path:
                        dest = Path(dest_path)
                        if _download_outside_lock(url, dest):
                            out["arquivo"] = str(dest)
                            out["tamanho_bytes"] = dest.stat().st_size
                            self._register_media([real_mid, cid], u, source_file=dest)
                        else:
                            return {"ok": False, "erro": "DOWNLOAD_FAILED", "url": url, "cdp_url": u}
                    else:
                        self._register_media([real_mid, cid], u)
                    return out

            failed_err = ""
            any_pending = False
            for cid in ids:
                st = (statuses or {}).get(cid) or {}
                if st.get("falhou"):
                    failed_err = st.get("erro") or "MEDIA_FAILED"
                elif not st.get("sumiu"):
                    any_pending = True
            if failed_err and not any_pending:
                with ep.poll_cond:
                    for clean_id in ids:
                        ep.active_video_poll_ids.discard(clean_id)
                return {"ok": False, "erro": failed_err, "status": statuses, "cdp_url": u}
            if kind != "video":
                time.sleep(poll_interval_s)

        return {"ok": False, "erro": "TIMEOUT_POLLING_FLOW", "candidatos": ids, "cdp_url": u}

    def generate_text(
        self,
        prompt: str,
        system_prompt: str = "",
        model: str = "gemini-3-flash-preview",
        cdp_url: str | None = None,
    ) -> dict[str, Any]:
        """Call Google Flow's built-in text generation RPC (`agJzFb` / `c.texto`) using the active CDP session."""
        eps = self.discover_endpoints()
        if not eps and not cdp_url:
            return {"ok": False, "text": "", "error": "NO_CDP_ENDPOINT", "cdp_url": ""}
        u = self._resolve_effective_cdp(cdp_url)
        prompt_clean = " ".join(str(prompt or "").splitlines()).strip()
        system_clean = " ".join(str(system_prompt or "").splitlines()).strip()
        res = self._eval_js(
            """async ({ prompt, sistema, modelo }) => {
                const c = window.__zerumCandidateCoreV1;
                if (!c || typeof c.texto !== 'function') return { ok: false, erro: 'CORE_NAO_INJETADO' };
                const info = c.info();
                return await c.texto({ prompt, sistema, partes: [], modelo, proj: info.projeto });
            }""",
            {"prompt": prompt_clean, "sistema": system_clean, "modelo": model},
            cdp_url=u,
            timeout_s=90.0,
        )
        if not isinstance(res, dict):
            return {"ok": False, "text": "", "error": "FLOW_TEXT_FAILED", "cdp_url": u}
        txt = str(res.get("texto") or res.get("text") or "").strip()
        return {
            "ok": bool(res.get("ok") and txt),
            "text": txt,
            "texto": txt,
            "error": str(res.get("erro") or ""),
            "cdp_url": u,
        }

    def generate_preview_image(
        self,
        prompt: str,
        output_path: str | Path,
        model: str | None = None,
        aspect: int = 2,
        cdp_url: str | None = None,
    ) -> dict[str, Any]:
        """Generate a single storyboard preview frame and download it to `output_path`."""
        dest = Path(output_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        r_img = self.generate_image(prompt=prompt, refs=[], model=model, aspect=aspect, cdp_url=cdp_url)
        if not isinstance(r_img, dict) or not (r_img.get("ok") or r_img.get("cands")):
            return {
                "ok": False,
                "output_path": "",
                "mediaId": "",
                "error": str((r_img or {}).get("erro") or "IMAGE_DISPATCH_FAILED"),
                "cdp_url": str((r_img or {}).get("cdp_url") or ""),
            }
        w_img = self.poll_media(
            r_img,
            kind="image",
            dest_path=dest,
            timeout_s=180,
            poll_interval_s=2.5,
            cdp_url=r_img.get("cdp_url") or cdp_url,
        )
        if not w_img.get("ok"):
            return {
                "ok": False,
                "output_path": "",
                "mediaId": "",
                "error": str(w_img.get("erro") or "IMAGE_POLL_FAILED"),
                "cdp_url": str(w_img.get("cdp_url") or ""),
            }
        return {
            "ok": True,
            "output_path": str(dest),
            "path": str(dest),
            "mediaId": str(w_img.get("mediaId") or ""),
            "error": "",
            "cdp_url": str(w_img.get("cdp_url") or ""),
        }
