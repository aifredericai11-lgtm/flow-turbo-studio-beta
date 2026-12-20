"""
BatchRunner — Pilot-First & Scalable Batch Video Orchestrator (`flow_engine/runner.py`).

Features:
- Accepts `FormatRecipe`, dict, or path to JSON recipe file.
- Defaults strictly to `veo_3_1_i2v_lite_low_priority` (0 credits) and pilot-first (`count=3`).
- Applies pre-flight `sanitize_recipe()` before Flow calls.
- Auto-downgrades prompt tier on `PUBLIC_ERROR_UNSAFE_GENERATION` / `SEXUAL` / `AUDIO_FILTERED`
  and regenerates frame seed on `PUBLIC_ERROR_PROMINENT_PEOPLE_FILTER_FAILED`.
- Emits non-blocking lifecycle events to optional `adapters/` plugins.
"""

from __future__ import annotations

import json
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any

from adapters.base import AdapterRegistry
from flow_engine.assembler import VideoAssembler
from flow_engine.audio_cut import compute_phonetic_trim
from flow_engine.client import FlowClient
from flow_engine.config import FlowStudioConfig
from flow_engine.models import BatchJob, FormatRecipe, VideoResult
from flow_engine.safety import sanitize_prompt, sanitize_recipe
from flow_engine.visual_judge import VisualJudge

_SAFETY_ERRORS = (
    "PUBLIC_ERROR_UNSAFE_GENERATION",
    "PUBLIC_ERROR_SEXUAL",
    "PUBLIC_ERROR_AUDIO_FILTERED",
)


class BatchRunner:
    """Orchestrates pilot runs (`count=3`) and batch runs (`count=N`) cleanly."""

    def __init__(
        self,
        config: FlowStudioConfig | None = None,
        client: FlowClient | None = None,
        adapters: AdapterRegistry | None = None,
        assembler: VideoAssembler | None = None,
        visual_judge: VisualJudge | None = None,
    ) -> None:
        self.config = config or FlowStudioConfig.from_env()
        self.config.ensure_dirs()
        self.client = client or FlowClient(self.config)
        self.adapters = adapters or AdapterRegistry.from_config(self.config)
        self.assembler = assembler or VideoAssembler(self.config)
        self.visual_judge = visual_judge or VisualJudge(self.config, lazy_models=True)
        self._jobs_lock = threading.Lock()
        self._jobs: dict[str, BatchJob] = {}
        self._load_jobs()

    def _load_jobs(self) -> None:
        db = self.config.jobs_db_path
        if not db.exists():
            return
        try:
            raw = json.loads(db.read_text(encoding="utf-8"))
            for jid, jdata in (raw.get("jobs") or {}).items():
                self._jobs[jid] = BatchJob.model_validate(jdata)
        except Exception:
            pass

    def _save_jobs(self) -> None:
        db = self.config.jobs_db_path
        db.parent.mkdir(parents=True, exist_ok=True)
        with self._jobs_lock:
            payload = {"jobs": {k: v.model_dump() for k, v in self._jobs.items()}}
        db.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def _coerce_recipe(recipe: FormatRecipe | dict[str, Any] | str | Path) -> FormatRecipe:
        if isinstance(recipe, (str, Path)):
            p = Path(recipe)
            data = json.loads(p.read_text(encoding="utf-8"))
            return FormatRecipe.from_input(data)
        return FormatRecipe.from_input(recipe)

    def get_status(self, job_id: str | None = None) -> dict[str, Any]:
        with self._jobs_lock:
            if job_id:
                job = self._jobs.get(job_id)
                if not job:
                    return {"ok": False, "error": f"Job not found: {job_id}"}
                return {"ok": True, "job": job.model_dump()}
            latest = list(self._jobs.values())[-1].model_dump() if self._jobs else None
            return {
                "ok": True,
                "total_jobs": len(self._jobs),
                "latest": latest,
                "active_adapters": self.adapters.active_adapters,
            }

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._jobs_lock:
            return [j.model_dump() for j in self._jobs.values()]

    def run_pilots(
        self,
        recipe: FormatRecipe | dict[str, Any] | str | Path,
        count: int = 3,
        model: str | None = None,
        dry_run: bool = False,
        cdp_url: str | None = None,
    ) -> BatchJob:
        return self._execute_job(
            recipe=recipe,
            count=max(1, min(5, int(count))),
            mode="pilots",
            model=model,
            dry_run=dry_run,
            cdp_url=cdp_url,
        )

    def run_batch(
        self,
        recipe: FormatRecipe | dict[str, Any] | str | Path,
        count: int = 10,
        model: str | None = None,
        dry_run: bool = False,
        cdp_url: str | None = None,
    ) -> BatchJob:
        return self._execute_job(
            recipe=recipe,
            count=max(1, int(count)),
            mode="batch",
            model=model,
            dry_run=dry_run,
            cdp_url=cdp_url,
        )

    def _execute_job(
        self,
        *,
        recipe: FormatRecipe | dict[str, Any] | str | Path,
        count: int,
        mode: str,
        model: str | None,
        dry_run: bool,
        cdp_url: str | None,
    ) -> BatchJob:
        rec_raw = self._coerce_recipe(recipe)
        preserve_exact = bool(rec_raw.preserve_exact_copy or rec_raw.metadata.get("preserve_exact_copy"))
        if preserve_exact:
            # Keep user's exact spoken copy intact; only audit non-destructively
            rec = rec_raw
            _, safety_changes = sanitize_recipe(rec_raw.model_dump(), retry_tier=0)
        else:
            sanitized_dict, safety_changes = sanitize_recipe(rec_raw.model_dump(), retry_tier=0)
            rec = FormatRecipe.from_input(sanitized_dict)

        video_model = model or rec.video_model or self.config.default_video_model
        job_id = f"{rec.format_id}_{mode}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        job = BatchJob(
            job_id=job_id,
            format_id=rec.format_id,
            mode=mode,
            requested_count=count,
            status="running",
            video_model=video_model,
            dry_run=dry_run,
        )
        with self._jobs_lock:
            self._jobs[job_id] = job
        self._save_jobs()

        self.adapters.emit(
            "job_started",
            {
                "job_id": job_id,
                "format_id": rec.format_id,
                "mode": mode,
                "count": count,
                "video_model": video_model,
                "dry_run": dry_run,
                "safety_rewrites": safety_changes,
            },
        )

        out_dir = self.config.output_dir / job_id
        out_dir.mkdir(parents=True, exist_ok=True)

        try:
            if dry_run:
                results = [
                    self._simulate_dry_run_video(job_id, idx, rec, out_dir, video_model, safety_changes)
                    for idx in range(1, count + 1)
                ]
            else:
                results = self._run_live_videos(job_id, count, rec, out_dir, video_model, cdp_url=cdp_url)

            job.results = results
            job.completed_count = sum(1 for r in results if r.ok)
            job.failed_count = sum(1 for r in results if not r.ok)
            job.status = "completed" if job.completed_count > 0 else "failed"
            job.updated_at = datetime.now().isoformat(timespec="seconds")
        except Exception as exc:
            job.status = "failed"
            job.error = str(exc)
            job.updated_at = datetime.now().isoformat(timespec="seconds")

        self._save_jobs()
        self.adapters.emit(
            "job_completed" if job.status == "completed" else "job_failed",
            {
                "job_id": job.job_id,
                "format_id": job.format_id,
                "status": job.status,
                "completed_count": job.completed_count,
                "failed_count": job.failed_count,
                "output_dir": str(out_dir),
                "error": job.error,
            },
        )
        return job

    def _simulate_dry_run_video(
        self,
        job_id: str,
        idx: int,
        rec: FormatRecipe,
        out_dir: Path,
        video_model: str,
        safety_changes: list[str],
    ) -> VideoResult:
        plan_path = out_dir / f"{rec.format_id}_V{idx:03d}_plan.json"
        plan_path.write_text(
            json.dumps(
                {
                    "job_id": job_id,
                    "video_index": idx,
                    "video_model": video_model,
                    "recipe": rec.model_dump(),
                    "safety_rewrites": safety_changes,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return VideoResult(
            job_id=job_id,
            video_index=idx,
            ok=True,
            output_path=str(plan_path),
            duration_s=round(5.5 * max(1, len(rec.scenes)), 2),
            elapsed_s=0.01,
            model_used=video_model,
            qc_notes=["dry_run_plan_generated", *safety_changes[:5]],
            dry_run=True,
        )

    def _generate_slot_video(
        self,
        *,
        slot_tag: str,
        image_prompt: str,
        video_prompt: str,
        speech: str,
        aspect_image: int,
        aspect_video: int,
        ref_media_ids: list[str],
        ref_image_paths: list[str],
        anchor_f1_id: str,
        rec: FormatRecipe,
        wdir: Path,
        video_model: str,
        cdp_url: str | None,
        is_zero_face: bool,
        two_people: bool,
    ) -> tuple[bool, Path | None, str, str]:
        """Generate a single Flow video slot (image frame + Veo clip + VisualJudge). Returns `(ok, clip_path, frame_id, err)`."""
        cur_frame_id = ""
        if image_prompt.strip():
            ref_ids = list(ref_media_ids)
            for ref_p in ref_image_paths:
                up = self.client.upload_media(ref_p, cdp_url=cdp_url)
                if up.get("ok") and up.get("mediaId"):
                    ref_ids.append(str(up["mediaId"]))
            if anchor_f1_id and anchor_f1_id not in ref_ids:
                ref_ids.insert(0, anchor_f1_id)
            img_path = wdir / f"frame_{slot_tag}.jpg"
            r_img = self.client.generate_image(
                prompt=image_prompt,
                refs=ref_ids,
                model=rec.image_model or self.config.default_image_model,
                aspect=aspect_image,
                cdp_url=cdp_url,
            )
            w_img = self.client.poll_media(r_img, kind="image", dest_path=img_path, timeout_s=180, cdp_url=cdp_url)
            if not w_img.get("ok") or not w_img.get("mediaId"):
                return False, None, "", f"Frame {slot_tag} failed: {w_img.get('erro', 'UNKNOWN')}"
            cur_frame_id = str(w_img["mediaId"])

        clip_path = wdir / f"slot_{slot_tag}.mp4"
        retry_tier = 0
        last_err = ""
        for att in range(1, 4):
            raw_v_prompt = video_prompt or speech
            if retry_tier == 0 and (rec.preserve_exact_copy or rec.metadata.get("preserve_exact_copy")):
                v_prompt = raw_v_prompt
            else:
                v_prompt, _ = sanitize_prompt(raw_v_prompt, retry_tier=retry_tier)
            r_vid = self.client.generate_video(
                prompt=v_prompt,
                first_frame_id=cur_frame_id or None,
                model=video_model,
                kind="i2v" if cur_frame_id else "t2v",
                aspect=aspect_video,
                cdp_url=cdp_url,
            )
            w_vid = self.client.poll_media(
                r_vid,
                kind="video",
                dest_path=clip_path,
                timeout_s=360,
                poll_interval_s=3.0,
                cdp_url=cdp_url,
            )
            err_code = str(w_vid.get("erro") or "")
            if not w_vid.get("ok") or not clip_path.exists():
                last_err = err_code or "VIDEO_POLL_FAILED"
                if any(se in last_err for se in _SAFETY_ERRORS):
                    retry_tier += 1
                    continue
                if "PROMINENT_PEOPLE" in last_err and image_prompt.strip():
                    safe_img_p, _ = sanitize_prompt(image_prompt, retry_tier=1)
                    r_reimg = self.client.generate_image(
                        prompt=safe_img_p,
                        refs=[anchor_f1_id] if anchor_f1_id else [],
                        model=rec.image_model or self.config.default_image_model,
                        aspect=aspect_image,
                        cdp_url=cdp_url,
                    )
                    w_reimg = self.client.poll_media(
                        r_reimg,
                        kind="image",
                        dest_path=wdir / f"frame_{slot_tag}_r{att}.jpg",
                        timeout_s=180,
                        cdp_url=r_reimg.get("cdp_url") or cdp_url,
                    )
                    if w_reimg.get("ok") and w_reimg.get("mediaId"):
                        cur_frame_id = str(w_reimg["mediaId"])
                    continue
                time.sleep(2.0)
                continue

            trim = compute_phonetic_trim(clip_path, speech)
            t_ini = float(trim.get("trim_start") or 0.0)
            t_dur = float(trim.get("duracao_final_s") or 5.5)
            ok_vis, why_vis, _ = self.visual_judge.audit_clip_visual(
                clip_path,
                t_start=t_ini,
                t_end=t_ini + t_dur,
                expected_max_faces=0 if is_zero_face else (2 if two_people else 1),
                max_allowed_hands=4 if two_people else 2,
            )
            if not ok_vis:
                last_err = why_vis
                clip_path.unlink(missing_ok=True)
                continue
            return True, clip_path, cur_frame_id, ""

        return False, None, cur_frame_id, last_err or "SLOT_GENERATION_FAILED"

    def _produce_single_live_video(
        self,
        job_id: str,
        idx: int,
        rec: FormatRecipe,
        out_dir: Path,
        video_model: str,
        cdp_url: str | None,
    ) -> VideoResult:
        t0 = time.time()
        wdir = self.config.work_dir / job_id / f"V{idx:03d}"
        wdir.mkdir(parents=True, exist_ok=True)
        out_mp4 = out_dir / f"{rec.format_id}_V{idx:03d}.mp4"
        scenes = rec.scenes
        if not scenes:
            return VideoResult(job_id=job_id, video_index=idx, ok=False, error="Recipe has no scenes")

        try:
            clip_paths: list[Path] = []
            scenes_meta: list[dict[str, Any]] = []
            f1_id = ""

            for s_i, sc in enumerate(scenes):
                # 1) Resolve Primary slot (clip/image on disk OR generated via Flow)
                if sc.primary_source_type in ("clip", "image"):
                    p_media = Path(sc.primary_media_path)
                    if not p_media.is_file():
                        return VideoResult(
                            job_id=job_id,
                            video_index=idx,
                            ok=False,
                            error=f"Scene {s_i + 1} primary {sc.primary_source_type} not found: {p_media}",
                            elapsed_s=round(time.time() - t0, 2),
                        )
                    prim_path = p_media
                    prim_trim = float(sc.primary_trim_start or 0.0)
                    prim_dur = float(sc.primary_duration_s or 6.0)
                else:
                    ok_p, p_clip, fid_p, err_p = self._generate_slot_video(
                        slot_tag=f"{s_i + 1}_p",
                        image_prompt=sc.image_prompt,
                        video_prompt=sc.video_prompt,
                        speech=sc.speech,
                        aspect_image=sc.aspect_image,
                        aspect_video=sc.aspect_video,
                        ref_media_ids=sc.reference_media_ids,
                        ref_image_paths=sc.reference_image_paths,
                        anchor_f1_id=f1_id if s_i > 0 else "",
                        rec=rec,
                        wdir=wdir,
                        video_model=video_model,
                        cdp_url=cdp_url,
                        is_zero_face=sc.is_zero_face,
                        two_people=sc.two_people,
                    )
                    if not ok_p or p_clip is None:
                        return VideoResult(
                            job_id=job_id,
                            video_index=idx,
                            ok=False,
                            error=f"Scene {s_i + 1} primary failed: {err_p}",
                            elapsed_s=round(time.time() - t0, 2),
                            model_used=video_model,
                        )
                    if s_i == 0 and fid_p:
                        f1_id = fid_p
                    prim_path = p_clip
                    prim_trim = 0.0
                    prim_dur = float(sc.primary_duration_s or 6.0)

                # 2) Resolve Secondary slot & compose layout if multi-slot
                sec_slot = sc.secondary_slot
                if sc.layout != "fullscreen" and sec_slot is not None:
                    if sec_slot.source_type in ("clip", "image"):
                        s_media = Path(sec_slot.media_path)
                        if not s_media.is_file():
                            return VideoResult(
                                job_id=job_id,
                                video_index=idx,
                                ok=False,
                                error=f"Scene {s_i + 1} secondary {sec_slot.source_type} not found: {s_media}",
                                elapsed_s=round(time.time() - t0, 2),
                            )
                        sec_path = s_media
                        sec_trim = float(sec_slot.trim_start or 0.0)
                    else:
                        ok_s, s_clip, _, err_s = self._generate_slot_video(
                            slot_tag=f"{s_i + 1}_s",
                            image_prompt=sec_slot.image_prompt,
                            video_prompt=sec_slot.video_prompt,
                            speech=sec_slot.speech,
                            aspect_image=sc.aspect_image,
                            aspect_video=sc.aspect_video,
                            ref_media_ids=[],
                            ref_image_paths=[],
                            anchor_f1_id="",
                            rec=rec,
                            wdir=wdir,
                            video_model=video_model,
                            cdp_url=cdp_url,
                            is_zero_face=False,
                            two_people=False,
                        )
                        if not ok_s or s_clip is None:
                            return VideoResult(
                                job_id=job_id,
                                video_index=idx,
                                ok=False,
                                error=f"Scene {s_i + 1} secondary failed: {err_s}",
                                elapsed_s=round(time.time() - t0, 2),
                                model_used=video_model,
                            )
                        sec_path = s_clip
                        sec_trim = 0.0

                    composed_path = wdir / f"composed_{s_i + 1}.mp4"
                    target_dur = max(1.0, min(prim_dur, float(sec_slot.duration_s or prim_dur)))
                    self.assembler.compose_scene_layout(
                        prim_path,
                        sec_path,
                        composed_path,
                        layout=sc.layout,
                        audio_source=sc.audio_source,
                        pip_position=sc.pip_position,
                        duration_s=target_dur,
                        primary_trim_start=prim_trim,
                        secondary_trim_start=sec_trim,
                    )
                    final_scene_clip = composed_path
                    scene_trim = 0.0
                    scene_dur = target_dur
                    spoken_txt = sec_slot.speech if sc.audio_source == "secondary" else sc.speech
                    if spoken_txt.strip() and sc.primary_source_type == "generated" and sc.audio_source != "secondary":
                        trim = compute_phonetic_trim(final_scene_clip, spoken_txt)
                        scene_trim = float(trim.get("trim_start") or 0.0)
                        scene_dur = float(trim.get("duracao_final_s") or target_dur)
                        aligned_words = trim.get("palavras_alinhadas") or []
                    else:
                        aligned_words = []
                else:
                    if sc.primary_source_type == "image":
                        norm_clip = wdir / f"norm_img_{s_i + 1}.mp4"
                        self.assembler.compose_scene_layout(
                            prim_path,
                            None,
                            norm_clip,
                            layout="fullscreen",
                            duration_s=prim_dur,
                        )
                        final_scene_clip = norm_clip
                        scene_trim = 0.0
                        scene_dur = prim_dur
                        aligned_words = []
                    elif sc.primary_source_type == "clip":
                        norm_clip = wdir / f"norm_clip_{s_i + 1}.mp4"
                        self.assembler.compose_scene_layout(
                            prim_path,
                            None,
                            norm_clip,
                            layout="fullscreen",
                            duration_s=prim_dur,
                            primary_trim_start=prim_trim,
                        )
                        final_scene_clip = norm_clip
                        scene_trim = 0.0
                        scene_dur = prim_dur
                        aligned_words = []
                    else:
                        final_scene_clip = prim_path
                        trim = compute_phonetic_trim(final_scene_clip, sc.speech)
                        scene_trim = float(trim.get("trim_start") or 0.0)
                        scene_dur = float(trim.get("duracao_final_s") or 5.5)
                        aligned_words = trim.get("palavras_alinhadas") or []

                clip_paths.append(final_scene_clip)
                scenes_meta.append(
                    {
                        "numero": s_i + 1,
                        "trim_start": scene_trim,
                        "duracao": scene_dur,
                        "fala": sc.speech,
                        "palavras": aligned_words,
                    }
                )

            # Phase 3: Single-pass assembly + PDQF check
            self.assembler.assemble_single_pass(
                clip_paths,
                scenes_meta,
                out_mp4,
                work_dir=wdir / "assemble",
                subtitle_style=rec.subtitle_style,
                cta_word=rec.cta_word,
            )
            ok_iso, why_iso, _ = self.visual_judge.audit_pdqf_isolation(out_mp4, out_dir)
            qc_notes = [why_iso] if ok_iso else [f"pdqf_warn:{why_iso}"]
            dur_total = round(sum(float(m["duracao"]) for m in scenes_meta), 2)
            self.adapters.emit(
                "video_ready",
                {"job_id": job_id, "video_index": idx, "output_path": str(out_mp4), "duration_s": dur_total},
            )
            return VideoResult(
                job_id=job_id,
                video_index=idx,
                ok=True,
                output_path=str(out_mp4),
                duration_s=dur_total,
                elapsed_s=round(time.time() - t0, 2),
                model_used=video_model,
                qc_notes=qc_notes,
            )
        finally:
            shutil.rmtree(wdir, ignore_errors=True)

    def _run_live_videos(
        self,
        job_id: str,
        count: int,
        rec: FormatRecipe,
        out_dir: Path,
        video_model: str,
        cdp_url: str | None,
    ) -> list[VideoResult]:
        can_superbatch = (
            count >= 2
            and bool(rec.scenes)
            and all(
                sc.primary_source_type == "generated"
                and sc.secondary_slot is None
                and sc.layout == "fullscreen"
                and bool(sc.image_prompt.strip())
                for sc in rec.scenes
            )
        )
        if not can_superbatch:
            workers = min(self.config.max_workers, max(1, count))
            results: list[VideoResult] = []
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futs = {
                    ex.submit(self._produce_single_live_video, job_id, idx, rec, out_dir, video_model, cdp_url): idx
                    for idx in range(1, count + 1)
                }
                for fut in as_completed(futs):
                    results.append(fut.result())
            results.sort(key=lambda r: r.video_index)
            return results

        return self._run_live_superbatch_23x(
            job_id=job_id,
            count=count,
            rec=rec,
            out_dir=out_dir,
            video_model=video_model,
            cdp_url=cdp_url,
        )

    def _run_live_superbatch_23x(
        self,
        *,
        job_id: str,
        count: int,
        rec: FormatRecipe,
        out_dir: Path,
        video_model: str,
        cdp_url: str | None,
    ) -> list[VideoResult]:
        """
        High-throughput 3-phase pipeline:
        - Phase 1A/1B: `ogiZ0b` image batches (up to 6/token) across image endpoints.
        - Phase 2: `eb1hJf` video batches (`chunk_max <= 23` takes per 1 reCAPTCHA token!)
          + single coalesced `jwpduf` polling + parallel downloads.
        - Phase 3: Parallel Whisper phonetic trim + NVENC assembly.
        """
        t_batch_start = time.time()
        work_root = self.config.work_dir / job_id
        work_root.mkdir(parents=True, exist_ok=True)
        img_model = rec.image_model or self.config.default_image_model
        img_chunk_sz = 6
        vid_chunk_sz = min(23, max(1, int(self.config.video_chunk_max or 23)))

        endpoints = self.client.discover_endpoints() or [cdp_url or self.client.default_cdp_url]
        frame_ids: dict[tuple[int, int], str] = {}
        uploaded_ref_cache: dict[str, str] = {}

        try:
            # Resolve any disk reference paths once on primary image endpoint
            for sc in rec.scenes:
                for ref_p in sc.reference_image_paths:
                    if ref_p and ref_p not in uploaded_ref_cache:
                        up = self.client.upload_media(ref_p, cdp_url=cdp_url)
                        if up.get("ok") and up.get("mediaId"):
                            uploaded_ref_cache[ref_p] = str(up["mediaId"])

            def _run_img_chunks(items_with_keys: list[tuple[tuple[int, int], dict[str, Any]]]) -> None:
                if not items_with_keys:
                    return
                chunks = [items_with_keys[i : i + img_chunk_sz] for i in range(0, len(items_with_keys), img_chunk_sz)]

                def _one_chunk(c_idx: int, sub: list[tuple[tuple[int, int], dict[str, Any]]]) -> None:
                    target_ep = cdp_url or endpoints[c_idx % len(endpoints)]
                    payload_items = [it for _, it in sub]
                    r_img = self.client.generate_image_batch(
                        payload_items,
                        model=img_model,
                        aspect=payload_items[0].get("aspecto", 2),
                        cdp_url=target_ep,
                    )
                    out_items = (r_img or {}).get("items") or []
                    for pos, (key, _) in enumerate(sub):
                        if pos < len(out_items) and isinstance(out_items[pos], dict) and out_items[pos].get("mediaId"):
                            frame_ids[key] = str(out_items[pos]["mediaId"])

                with ThreadPoolExecutor(max_workers=min(len(endpoints) * 2, max(1, len(chunks)))) as ex:
                    futs = [ex.submit(_one_chunk, c_i, sub) for c_i, sub in enumerate(chunks)]
                    for fut in as_completed(futs):
                        fut.result()

            # Phase 1A: Scene 0 frames
            sc0 = rec.scenes[0]
            sc0_refs = list(sc0.reference_media_ids) + [
                uploaded_ref_cache[p] for p in sc0.reference_image_paths if p in uploaded_ref_cache
            ]
            s0_items = [
                (
                    (idx, 0),
                    {
                        "prompt": sc0.image_prompt,
                        "refs": list(sc0_refs),
                        "aspecto": sc0.aspect_image,
                    },
                )
                for idx in range(1, count + 1)
            ]
            _run_img_chunks(s0_items)

            # Phase 1B: Scene 1..N frames anchored to Scene 0 mediaId
            for s_i, sc in enumerate(rec.scenes[1:], start=1):
                base_refs = list(sc.reference_media_ids) + [
                    uploaded_ref_cache[p] for p in sc.reference_image_paths if p in uploaded_ref_cache
                ]
                sn_items: list[tuple[tuple[int, int], dict[str, Any]]] = []
                for idx in range(1, count + 1):
                    f1_id = frame_ids.get((idx, 0), "")
                    refs_here = ([f1_id] if f1_id else []) + [r for r in base_refs if r != f1_id]
                    sn_items.append(
                        (
                            (idx, s_i),
                            {
                                "prompt": sc.image_prompt,
                                "refs": refs_here,
                                "aspecto": sc.aspect_image,
                            },
                        )
                    )
                _run_img_chunks(sn_items)

            # Phase 2: Dispatch ALL video takes in 23x RPC chunks (1 reCAPTCHA token per <=23 takes)
            take_specs: list[tuple[int, int, dict[str, Any], Path]] = []
            for idx in range(1, count + 1):
                v_wdir = work_root / f"v_{idx:04d}"
                v_wdir.mkdir(parents=True, exist_ok=True)
                for s_i, sc in enumerate(rec.scenes):
                    fid = frame_ids.get((idx, s_i), "")
                    if not fid:
                        continue
                    raw_v_prompt = sc.video_prompt or sc.speech
                    if rec.preserve_exact_copy or rec.metadata.get("preserve_exact_copy"):
                        v_prompt = raw_v_prompt
                    else:
                        v_prompt, _ = sanitize_prompt(raw_v_prompt, retry_tier=0)
                    clip_path = v_wdir / f"slot_{s_i + 1}.mp4"
                    take_specs.append(
                        (
                            idx,
                            s_i,
                            {
                                "prompt": v_prompt,
                                "img": fid,
                                "first_frame_id": fid,
                                "modelo": video_model,
                                "aspecto": sc.aspect_video,
                            },
                            clip_path,
                        )
                    )

            clip_map: dict[tuple[int, int], Path] = {}
            failed_takes: list[tuple[int, int, str]] = []
            if take_specs:
                vid_payload = [sp[2] for sp in take_specs]
                aspect0 = rec.scenes[0].aspect_video if rec.scenes else 1
                batch_res = self.client.generate_video_batch(
                    vid_payload,
                    model=video_model,
                    aspect=aspect0,
                    cdp_url=cdp_url,
                    chunk_max=vid_chunk_sz,
                )
                dispatched_items = (batch_res or {}).get("items") or []

                def _poll_one(pos: int) -> tuple[int, int, bool, Path, str]:
                    idx, s_i, _, clip_path = take_specs[pos]
                    item_res = dispatched_items[pos] if pos < len(dispatched_items) else {"ok": False, "erro": "NOT_DISPATCHED"}
                    if not isinstance(item_res, dict) or not item_res.get("ok"):
                        return idx, s_i, False, clip_path, str((item_res or {}).get("erro") or "DISPATCH_FAIL")
                    w_vid = self.client.poll_media(
                        item_res,
                        kind="video",
                        dest_path=clip_path,
                        timeout_s=360,
                        poll_interval_s=2.4,
                        cdp_url=item_res.get("cdp_url") or cdp_url,
                    )
                    if w_vid.get("ok") and clip_path.exists():
                        return idx, s_i, True, clip_path, ""
                    return idx, s_i, False, clip_path, str(w_vid.get("erro") or "POLL_FAIL")

                with ThreadPoolExecutor(max_workers=min(23, len(take_specs))) as ex:
                    futs = [ex.submit(_poll_one, pos) for pos in range(len(take_specs))]
                    for fut in as_completed(futs):
                        idx, s_i, ok_t, cpath, err_t = fut.result()
                        if ok_t:
                            clip_map[(idx, s_i)] = cpath
                        else:
                            failed_takes.append((idx, s_i, err_t))

            # Retry only failed takes individually with safety tier downgrade
            for idx, s_i, _ in failed_takes:
                sc = rec.scenes[s_i]
                v_wdir = work_root / f"v_{idx:04d}"
                ok_s, cpath, _, _ = self._generate_slot_video(
                    slot_tag=f"{s_i + 1}_retry",
                    image_prompt="" if frame_ids.get((idx, s_i)) else sc.image_prompt,
                    video_prompt=sc.video_prompt,
                    speech=sc.speech,
                    aspect_image=sc.aspect_image,
                    aspect_video=sc.aspect_video,
                    ref_media_ids=sc.reference_media_ids,
                    ref_image_paths=sc.reference_image_paths,
                    anchor_f1_id=frame_ids.get((idx, 0), ""),
                    rec=rec,
                    wdir=v_wdir,
                    video_model=video_model,
                    cdp_url=cdp_url,
                    is_zero_face=sc.is_zero_face,
                    two_people=sc.two_people,
                )
                if ok_s and cpath and cpath.exists():
                    clip_map[(idx, s_i)] = cpath

            # Phase 3: Parallel Whisper trim + NVENC assembly
            def _assemble_one(idx: int) -> VideoResult:
                t_v0 = time.time()
                v_wdir = work_root / f"v_{idx:04d}"
                out_mp4 = out_dir / f"{rec.format_id}_V{idx:03d}.mp4"
                clip_paths: list[Path] = []
                scenes_meta: list[dict[str, Any]] = []
                for s_i, sc in enumerate(rec.scenes):
                    cpath = clip_map.get((idx, s_i))
                    if not cpath or not cpath.exists():
                        return VideoResult(
                            job_id=job_id,
                            video_index=idx,
                            ok=False,
                            elapsed_s=round(time.time() - t_batch_start, 2),
                            model_used=video_model,
                            error=f"Scene {s_i + 1} missing in superbatch",
                        )
                    trim = compute_phonetic_trim(cpath, sc.speech)
                    clip_paths.append(cpath)
                    scenes_meta.append(
                        {
                            "numero": s_i + 1,
                            "trim_start": float(trim.get("trim_start") or 0.0),
                            "duracao": float(trim.get("duracao_final_s") or 5.5),
                            "fala": sc.speech,
                            "palavras": trim.get("palavras_alinhadas") or [],
                        }
                    )
                self.assembler.assemble_single_pass(
                    clip_paths,
                    scenes_meta,
                    out_mp4,
                    work_dir=v_wdir / "assemble",
                    subtitle_style=rec.subtitle_style,
                    cta_word=rec.cta_word,
                )
                ok_iso, why_iso, _ = self.visual_judge.audit_pdqf_isolation(out_mp4, out_dir)
                qc_notes = [why_iso] if ok_iso else [f"pdqf_warn:{why_iso}"]
                dur_total = round(sum(float(m["duracao"]) for m in scenes_meta), 2)
                self.adapters.emit(
                    "video_ready",
                    {"job_id": job_id, "video_index": idx, "output_path": str(out_mp4), "duration_s": dur_total},
                )
                return VideoResult(
                    job_id=job_id,
                    video_index=idx,
                    ok=True,
                    output_path=str(out_mp4),
                    duration_s=dur_total,
                    elapsed_s=round(time.time() - t_v0, 2),
                    model_used=video_model,
                    qc_notes=qc_notes,
                )

            results: list[VideoResult] = []
            with ThreadPoolExecutor(max_workers=min(8, max(1, count))) as ex:
                futs = {ex.submit(_assemble_one, idx): idx for idx in range(1, count + 1)}
                for fut in as_completed(futs):
                    results.append(fut.result())
            results.sort(key=lambda r: r.video_index)
            return results
        finally:
            shutil.rmtree(work_root, ignore_errors=True)

    def run_matrix(
        self,
        recipes: list[FormatRecipe | dict[str, Any] | str | Path],
        count_per_variation: int = 1,
        model: str | None = None,
        dry_run: bool = False,
        cdp_url: str | None = None,
    ) -> BatchJob:
        """
        Execute a combinatorial matrix of variations (`N hooks x M mechanisms x K visuals`).
        Preserves exact spoken copy (`preserve_exact_copy=True`) and defaults to
        `veo_3_1_i2v_lite_low_priority` (0 credits).
        """
        if not recipes:
            raise ValueError("recipes list cannot be empty")
        per_var = max(1, int(count_per_variation))
        video_model = model or self.config.default_video_model
        coerced: list[FormatRecipe] = []
        for raw_r in recipes:
            r_obj = self._coerce_recipe(raw_r)
            if not r_obj.preserve_exact_copy:
                r_obj = r_obj.model_copy(update={"preserve_exact_copy": True})
            coerced.append(r_obj)

        total_count = len(coerced) * per_var
        job_id = f"MATRIX_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        job = BatchJob(
            job_id=job_id,
            format_id=f"MATRIX_{len(coerced)}V",
            mode="matrix",
            requested_count=total_count,
            status="running",
            video_model=video_model,
            dry_run=dry_run,
        )
        with self._jobs_lock:
            self._jobs[job_id] = job
        self._save_jobs()

        self.adapters.emit(
            "job_started",
            {
                "job_id": job_id,
                "mode": "matrix",
                "variations": len(coerced),
                "count": total_count,
                "video_model": video_model,
                "dry_run": dry_run,
            },
        )

        out_dir = self.config.output_dir / job_id
        out_dir.mkdir(parents=True, exist_ok=True)
        tasks: list[tuple[int, FormatRecipe]] = []
        v_idx = 1
        for rec in coerced:
            for _ in range(per_var):
                tasks.append((v_idx, rec))
                v_idx += 1

        try:
            if dry_run:
                results = [
                    self._simulate_dry_run_video(job_id, idx, rec, out_dir, video_model, [])
                    for idx, rec in tasks
                ]
            else:
                workers = min(self.config.max_workers, max(1, len(tasks)))
                results = []
                with ThreadPoolExecutor(max_workers=workers) as ex:
                    futs = {
                        ex.submit(self._produce_single_live_video, job_id, idx, rec, out_dir, video_model, cdp_url): idx
                        for idx, rec in tasks
                    }
                    for fut in as_completed(futs):
                        results.append(fut.result())
                results.sort(key=lambda r: r.video_index)

            job.results = results
            job.completed_count = sum(1 for r in results if r.ok)
            job.failed_count = sum(1 for r in results if not r.ok)
            job.status = "completed" if job.completed_count > 0 else "failed"
            job.updated_at = datetime.now().isoformat(timespec="seconds")
        except Exception as exc:
            job.status = "failed"
            job.error = str(exc)
            job.updated_at = datetime.now().isoformat(timespec="seconds")

        self._save_jobs()
        self.adapters.emit(
            "job_completed" if job.status == "completed" else "job_failed",
            {
                "job_id": job.job_id,
                "mode": "matrix",
                "status": job.status,
                "completed_count": job.completed_count,
                "failed_count": job.failed_count,
                "output_dir": str(out_dir),
                "error": job.error,
            },
        )
        return job
