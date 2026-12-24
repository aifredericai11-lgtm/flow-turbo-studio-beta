"""
VisualJudge — Deterministic Visual, Anatomical & Anti-UI/Anti-PDQF Gate (`flow_engine/visual_judge.py`).

Uses OpenCV (always available) + optional YuNet/SFace ONNX (cached in `config.models_dir`)
and optional MediaPipe Hands/Pose, with zero hardcoded external paths.
"""

from __future__ import annotations

import threading
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING, Any

import cv2
import numpy as np

if TYPE_CHECKING:
    from flow_engine.config import FlowStudioConfig

_YUNET_URL = "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
_SFACE_URL = "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx"


def compute_dhash_64(bgr: np.ndarray) -> int:
    gray = cv2.cvtColor(cv2.resize(bgr, (9, 8), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    diff = gray[:, 1:] > gray[:, :-1]
    val = 0
    for bit in diff.flatten():
        val = (val << 1) | int(bool(bit))
    return val


def hamming_dist_64(h1: int, h2: int) -> int:
    return bin(h1 ^ h2).count("1")


def detect_bottom_dark_ui_icons_bgr(bgr_360x640: np.ndarray) -> tuple[bool, str]:
    """Detect dark Reels/TikTok footer navigation bars with >= 3 aligned white icons."""
    h, w = bgr_360x640.shape[:2]
    sub = bgr_360x640[int(h * 0.89) : int(h * 0.996), :]
    if sub.size == 0:
        return False, ""
    hsv_s = cv2.cvtColor(sub, cv2.COLOR_BGR2HSV)
    gray_s = cv2.cvtColor(sub, cv2.COLOR_BGR2GRAY)
    med_loc = cv2.medianBlur(gray_s, 31)
    diff = gray_s.astype(np.int16) - med_loc.astype(np.int16)
    icon_m = (
        (gray_s >= 145)
        & (diff >= 34)
        & (hsv_s[:, :, 1] <= 58)
        & (med_loc <= 135)
    ).astype(np.uint8) * 255
    icon_m = cv2.morphologyEx(icon_m, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    n_cc, _, st, cents = cv2.connectedComponentsWithStats(icon_m, connectivity=8)
    icons: list[tuple[float, float]] = []
    for i in range(1, n_cc):
        iw = int(st[i, cv2.CC_STAT_WIDTH])
        ih = int(st[i, cv2.CC_STAT_HEIGHT])
        ia = int(st[i, cv2.CC_STAT_AREA])
        ar = iw / max(1.0, float(ih))
        if 9 <= iw <= 34 and 9 <= ih <= 32 and 0.50 <= ar <= 2.10 and 40 <= ia <= 540:
            icons.append((float(cents[i][0]), float(cents[i][1])))
    if len(icons) >= 3:
        for _, cy0 in icons:
            row_ic = [cx for cx, cy in icons if abs(cy - cy0) <= 5.5]
            if (
                len(row_ic) >= 3
                and min(row_ic) <= 0.26 * w
                and max(row_ic) >= 0.74 * w
                and (max(row_ic) - min(row_ic)) >= 0.54 * w
            ):
                return True, f"UI_NAV_ICONS_RODAPE(n={len(row_ic)})"
    return False, ""


class VisualJudge:
    """Thread-safe visual quality, anatomy, anti-UI, and anti-PDQF isolation gate."""

    def __init__(self, config: "FlowStudioConfig | None" = None, lazy_models: bool = True) -> None:
        from flow_engine.config import FlowStudioConfig

        self.config = config or FlowStudioConfig.from_env()
        self._lock = threading.Lock()
        self._yunet: Any = None
        self._sface: Any = None
        self._mp_hands: Any = None
        self._models_ready = False
        if not lazy_models:
            self._ensure_models()

    def _ensure_models(self) -> None:
        with self._lock:
            if self._models_ready:
                return
            self._models_ready = True
            # Optional MediaPipe Hands
            try:
                import mediapipe as mp  # type: ignore

                self._mp_hands = mp.solutions.hands.Hands(
                    static_image_mode=True, max_num_hands=6, min_detection_confidence=0.50
                )
            except Exception:
                self._mp_hands = None

            # Optional YuNet + SFace cached inside config.models_dir
            try:
                mdir = self.config.models_dir
                mdir.mkdir(parents=True, exist_ok=True)
                p_yu = mdir / "yunet.onnx"
                p_sf = mdir / "sface.onnx"
                if not p_yu.exists() or p_yu.stat().st_size < 100_000:
                    urllib.request.urlretrieve(_YUNET_URL, str(p_yu))
                if not p_sf.exists() or p_sf.stat().st_size < 10_000_000:
                    urllib.request.urlretrieve(_SFACE_URL, str(p_sf))
                self._yunet = cv2.FaceDetectorYN.create(str(p_yu), "", (360, 640), 0.38, 0.30, 5000)
                self._sface = cv2.FaceRecognizerSF.create(str(p_sf), "")
            except Exception:
                self._yunet = None
                self._sface = None

    @staticmethod
    def read_bgr(path: Path | str) -> np.ndarray:
        p = Path(path)
        data = np.frombuffer(p.read_bytes(), dtype=np.uint8)
        img = cv2.imdecode(data, cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError(f"Invalid image: {p}")
        return img

    def analyze_bgr(self, bgr_full: np.ndarray, *, load_biometrics: bool = True) -> dict[str, Any]:
        if load_biometrics:
            self._ensure_models()
        bgr = cv2.resize(bgr_full, (360, 640), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        small_gray = cv2.resize(gray, (90, 160), interpolation=cv2.INTER_AREA)

        n_faces = 0
        face_emb = None
        if self._yunet is not None and self._sface is not None:
            with self._lock:
                self._yunet.setInputSize((360, 640))
                _, faces = self._yunet.detect(bgr)
            if faces is not None and len(faces) > 0:
                primary_candidates = [f for f in faces if float(f[-1]) >= 0.48]
                if primary_candidates:
                    best_idx = max(
                        range(len(primary_candidates)),
                        key=lambda i: float(primary_candidates[i][2] * primary_candidates[i][3]),
                    )
                    best = primary_candidates[best_idx]
                    best_area = max(1.0, float(best[2] * best[3]))
                    secondary_faces = [
                        primary_candidates[i]
                        for i in range(len(primary_candidates))
                        if i != best_idx
                        and float(primary_candidates[i][-1]) >= 0.62
                        and float(primary_candidates[i][2] * primary_candidates[i][3]) >= 0.20 * best_area
                    ]
                    n_faces = 1 + len(secondary_faces)
                    with self._lock:
                        aligned = self._sface.alignCrop(bgr, best)
                        emb = self._sface.feature(aligned)
                    nrm = float(np.linalg.norm(emb))
                    if nrm > 1e-6:
                        face_emb = (emb / nrm).flatten()

        n_hands = 0
        if self._mp_hands is not None:
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            with self._lock:
                h_res = self._mp_hands.process(rgb)
            n_hands = len(h_res.multi_hand_landmarks) if h_res and h_res.multi_hand_landmarks else 0

        dark_ui, dark_ui_reason = detect_bottom_dark_ui_icons_bgr(bgr)
        return {
            "n_faces": n_faces,
            "face_emb": face_emb,
            "n_hands": n_hands,
            "dark_ui_bar": dark_ui,
            "dark_ui_reason": dark_ui_reason,
            "small_gray": small_gray,
            "dhash": compute_dhash_64(bgr),
        }

    def inspect_clip_no_ui_or_text(
        self,
        video_path: Path | str,
        trim_start: float = 0.0,
        duration: float = 6.0,
    ) -> tuple[bool, str]:
        """Deterministic OpenCV check for Reels/TikTok UI bars, comment pills, and mid-screen captions."""
        vp = Path(video_path)
        if not vp.exists():
            return False, "FILE_NOT_FOUND"
        cap = cv2.VideoCapture(str(vp))
        if not cap.isOpened():
            return False, "VIDEO_OPEN_FAIL"
        ok0, ref_full = cap.read()
        if not ok0 or ref_full is None:
            cap.release()
            return False, "VIDEO_CORRUPT"

        w, h = 360, 640
        ref = cv2.resize(ref_full, (w, h), interpolation=cv2.INTER_AREA)
        ok_ref, why_ref = detect_bottom_dark_ui_icons_bgr(ref)
        if ok_ref:
            cap.release()
            return False, f"UI_BAR_RODAPE({why_ref}@0.0s)"

        ref_b = ref[int(h * 0.78) :, :]
        ref_white_b = (ref_b[:, :, 0] > 232) & (ref_b[:, :, 1] > 232) & (ref_b[:, :, 2] > 232)
        y_mid0, y_mid1 = int(h * 0.20), int(h * 0.97)
        ref_mid = ref[y_mid0:y_mid1, :]
        ref_mid_hsv = cv2.cvtColor(ref_mid, cv2.COLOR_BGR2HSV)
        ref_glyph = (
            ((ref_mid_hsv[:, :, 1] <= 46) & (ref_mid_hsv[:, :, 2] >= 222))
            | ((ref_mid_hsv[:, :, 0] >= 15) & (ref_mid_hsv[:, :, 0] <= 40) & (ref_mid_hsv[:, :, 1] >= 135) & (ref_mid_hsv[:, :, 2] >= 175))
        )
        k_outline = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        k_orange = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 11))

        fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
        n_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        dur_total = max(0.5, n_frames / max(1.0, fps))
        t_end = min(dur_total - 0.05, max(0.5, trim_start + duration))

        max_w = 0.0
        max_outlined_txt = 0.0
        dark_ui_hit = ""

        for t in np.linspace(max(0.10, trim_start + 0.10), t_end, 10):
            cap.set(cv2.CAP_PROP_POS_MSEC, float(t) * 1000.0)
            ok, fr_full = cap.read()
            if not ok or fr_full is None:
                continue
            fr = cv2.resize(fr_full, (w, h), interpolation=cv2.INTER_AREA)
            ok_ic, why_ic = detect_bottom_dark_ui_icons_bgr(fr)
            if ok_ic:
                dark_ui_hit = f"{why_ic}@{t:.1f}s"
                break

            strip_b = fr[int(h * 0.78) :, :]
            diff_b = np.abs(strip_b.astype(np.int16) - ref_b.astype(np.int16)).mean(axis=2)
            white_now = (strip_b[:, :, 0] > 235) & (strip_b[:, :, 1] > 235) & (strip_b[:, :, 2] > 235)
            dark_b = ((strip_b[:, :, 0] < 75) & (strip_b[:, :, 1] < 75) & (strip_b[:, :, 2] < 75)).astype(np.uint8) * 255
            dark_halo = cv2.dilate(dark_b, k_outline) > 0
            new_w = float((white_now & (~ref_white_b) & (diff_b > 65) & dark_halo).mean())
            max_w = max(max_w, new_w)

            mid_fr = fr[y_mid0:y_mid1, :]
            mid_hsv = cv2.cvtColor(mid_fr, cv2.COLOR_BGR2HSV)
            diff_mid = np.abs(mid_fr.astype(np.int16) - ref_mid.astype(np.int16)).mean(axis=2)
            orange_pkg = cv2.inRange(mid_hsv, np.array([5, 110, 95]), np.array([26, 255, 255]))
            orange_dil = cv2.dilate(orange_pkg, k_orange) > 0
            now_glyph = (
                ((mid_hsv[:, :, 1] <= 46) & (mid_hsv[:, :, 2] >= 224))
                | ((mid_hsv[:, :, 0] >= 15) & (mid_hsv[:, :, 0] <= 40) & (mid_hsv[:, :, 1] >= 135) & (mid_hsv[:, :, 2] >= 175))
            )
            dark_mid = cv2.dilate((mid_hsv[:, :, 2] <= 72).astype(np.uint8) * 255, k_outline) > 0
            new_txt = now_glyph & (~ref_glyph) & (~orange_dil) & (diff_mid > 58) & dark_mid
            row_dens = new_txt.mean(axis=1)
            if len(row_dens) >= 22:
                band = float(np.convolve(row_dens, np.ones(22) / 22.0, mode="valid").max())
                max_outlined_txt = max(max_outlined_txt, band)

        cap.release()
        if dark_ui_hit:
            return False, f"UI_BAR_RODAPE({dark_ui_hit})"
        if max_w > 0.025:
            return False, f"TEXTO_RODAPE_VEO(white={max_w*100:.2f}%)"
        if max_outlined_txt > 0.055:
            return False, f"LEGENDA_MEIO_VEO(band={max_outlined_txt*100:.2f}%)"
        return True, "OK"

    def audit_clip_visual(
        self,
        mp4_path: Path | str,
        *,
        t_start: float = 0.0,
        t_end: float | None = None,
        expected_max_faces: int = 1,
        max_allowed_hands: int = 2,
        load_biometrics: bool = True,
    ) -> tuple[bool, str, dict[str, Any]]:
        """Sample clip frames for UI overlays, face count consistency, extra hands, and internal jump-cuts."""
        vp = Path(mp4_path)
        ok_ui, why_ui = self.inspect_clip_no_ui_or_text(vp, trim_start=t_start, duration=(t_end - t_start) if t_end else 6.0)
        if not ok_ui:
            return False, why_ui, {}

        cap = cv2.VideoCapture(str(vp))
        if not cap.isOpened():
            return False, "CAP_OPEN_FAIL", {}
        fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
        n_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        dur = max(0.5, n_frames / max(1.0, fps))
        eff_end = min(dur - 0.05, t_end if t_end is not None else dur)

        prev_gray = None
        base_emb = None
        max_faces = 0
        max_hands = 0
        face_hits: list[tuple[float, int]] = []
        hand_hits: list[tuple[float, int]] = []
        for t_s in np.linspace(max(0.05, t_start), max(t_start + 0.1, eff_end), 6):
            cap.set(cv2.CAP_PROP_POS_MSEC, float(t_s) * 1000.0)
            ok, fr = cap.read()
            if not ok or fr is None:
                continue
            an = self.analyze_bgr(fr, load_biometrics=load_biometrics)
            max_faces = max(max_faces, an["n_faces"])
            max_hands = max(max_hands, an["n_hands"])
            if expected_max_faces == 0 and an["n_faces"] >= 1:
                cap.release()
                return False, f"FLOATING_FACE_IN_ZERO_FACE_SCENE(n={an['n_faces']}@{t_s:.1f}s)", an
            if an["n_faces"] > expected_max_faces:
                face_hits.append((float(t_s), int(an["n_faces"])))
                if len(face_hits) >= 2:
                    t0_f, nf0 = face_hits[0]
                    cap.release()
                    return (
                        False,
                        f"EXTRA_FACE_DETECTED(n={nf0}>{expected_max_faces}@{t0_f:.1f}s,hits={len(face_hits)})",
                        an,
                    )
            if an["n_hands"] > max_allowed_hands:
                hand_hits.append((float(t_s), int(an["n_hands"])))
                if len(hand_hits) >= 2:
                    t0_h, nh0 = hand_hits[0]
                    cap.release()
                    return (
                        False,
                        f"EXTRA_HAND_OR_ARM(n={nh0}>{max_allowed_hands}@{t0_h:.1f}s,hits={len(hand_hits)})",
                        an,
                    )
            if prev_gray is not None:
                l1 = float(np.mean(cv2.absdiff(prev_gray, an["small_gray"])))
                if l1 > 28.0:
                    cap.release()
                    return False, f"INTERNAL_JUMP_CUT(l1={l1:.1f}@{t_s:.1f}s)", an
            prev_gray = an["small_gray"]
            if an["face_emb"] is not None:
                if base_emb is None:
                    base_emb = an["face_emb"]
                else:
                    sim = float(np.dot(base_emb, an["face_emb"]))
                    if sim < 0.42:
                        cap.release()
                        return False, f"IDENTITY_DRIFT(sim={sim:.2f}@{t_s:.1f}s)", an

        cap.release()
        return True, "OK", {"max_faces": max_faces, "max_hands": max_hands}

    def audit_pdqf_isolation(
        self,
        mp4_path: Path | str,
        batch_dir: Path | str,
        *,
        min_l1_between_videos: float = 26.0,
        min_dhash_between_videos: int = 16,
        min_l1_internal: float = 14.0,
    ) -> tuple[bool, str, dict[str, Any]]:
        """Ensure internal scene variety and >=26 L1 pixel / >=16 dHash isolation vs other batch videos."""
        vp = Path(mp4_path)
        bdir = Path(batch_dir)
        if not vp.exists() or vp.stat().st_size < 50_000:
            return False, "INVALID_FILE", {}
        cap = cv2.VideoCapture(str(vp))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        n_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        dur = n_frames / max(1.0, fps)
        times = [
            max(0.2, dur * 0.15),
            max(0.4, dur * 0.50),
            min(max(0.6, dur - 0.3), dur * 0.85),
        ]
        frames_sm: list[np.ndarray] = []
        hashes: list[int] = []
        for t in times:
            cap.set(cv2.CAP_PROP_POS_MSEC, min(max(0.05, dur - 0.05), t) * 1000.0)
            ok, fr = cap.read()
            if not ok or fr is None:
                cap.release()
                return False, f"FRAME_READ_FAIL({t:.1f}s)", {}
            frames_sm.append(cv2.resize(fr, (64, 64)).astype(np.float32))
            hashes.append(compute_dhash_64(fr))
        cap.release()

        internal_diffs = [
            round(float(np.mean(np.abs(frames_sm[i] - frames_sm[i + 1]))), 1)
            for i in range(len(frames_sm) - 1)
        ]

        others = [p for p in sorted(bdir.glob("*.mp4")) if p.resolve() != vp.resolve()][:25]
        min_l1_ext = 999.0
        min_dh_ext = 64
        violator = ""
        for op in others:
            cap2 = cv2.VideoCapture(str(op))
            fps2 = cap2.get(cv2.CAP_PROP_FPS) or 30.0
            n2 = int(cap2.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            dur2 = n2 / max(1.0, fps2)
            times2 = [max(0.2, dur2 * 0.15), max(0.4, dur2 * 0.50), min(max(0.6, dur2 - 0.3), dur2 * 0.85)]
            for idx_t, t in enumerate(times2):
                cap2.set(cv2.CAP_PROP_POS_MSEC, min(max(0.05, dur2 - 0.05), t) * 1000.0)
                ok2, fr2 = cap2.read()
                if not ok2 or fr2 is None:
                    continue
                sm2 = cv2.resize(fr2, (64, 64)).astype(np.float32)
                dh2 = compute_dhash_64(fr2)
                l1 = float(np.mean(np.abs(frames_sm[idx_t] - sm2)))
                dh = hamming_dist_64(hashes[idx_t], dh2)
                if l1 < min_l1_ext:
                    min_l1_ext = round(l1, 1)
                    violator = op.name
                min_dh_ext = min(min_dh_ext, dh)
            cap2.release()

        metrics_out = {
            "min_l1_ext": min_l1_ext if others else None,
            "min_dhash_ext": min_dh_ext if others else None,
            "internal_diffs": internal_diffs,
        }
        if others and (min_l1_ext < min_l1_between_videos or min_dh_ext < min_dhash_between_videos):
            return (
                False,
                f"PDQF_COLLISION_WITH_{violator}(L1={min_l1_ext},dHash={min_dh_ext})",
                metrics_out,
            )
        if internal_diffs and max(internal_diffs) < min_l1_internal:
            return False, f"REPEATED_INTERNAL_SCENES(diffs={internal_diffs})", metrics_out
        return True, "ISOLATION_OK", metrics_out
