"""Optional local advanced art reconstruction for hard textured regions.

The adapter intentionally stays tiny and product-owned.  It does not import or
vendor the GPL manga-image-translator runtime used during #84F28 benchmarking.

Runtime contract:
- model files are external assets, never Git-tracked product code;
- a model is loaded only after an exact SHA256 match;
- failure means unavailable/review, not force-render;
- inference is local only.
"""
from __future__ import annotations

import hashlib
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

import komyst.config.settings as config
from komyst.core.gpu import directml_enabled
from komyst.runtime import memory_guard


@dataclass(frozen=True)
class AdvancedInpaintDescriptor:
    model_id: str
    model_version: str
    expected_sha256: str
    expected_size_bytes: int
    backend: str
    source_url: str
    code_license: str
    model_license: str


ANIME_MANGA_LAMA_LARGE_JIT = AdvancedInpaintDescriptor(
    model_id="anime_manga_lama_large_jit",
    model_version="sanster-iopaint-anime-manga-big-lama-pt",
    expected_sha256=(
        "479d3afdcb7ed2fd944ed4ebcc39ca45b33491f0f2e43eb1000bd623cfb41823"
    ),
    expected_size_bytes=205_717_870,
    backend="torchscript",
    source_url=(
        "https://github.com/Sanster/models/releases/download/"
        "AnimeMangaInpainting/anime-manga-big-lama.pt"
    ),
    code_license="Apache-2.0 adapter pattern; product-owned minimal loader",
    model_license="NEEDS FUTURE REVIEW for public redistribution",
)


class AdvancedInpaintUnavailable(RuntimeError):
    pass


class AdvancedInpaintIntegrityError(RuntimeError):
    pass


class AdvancedArtInpainter:
    """Lazy, reusable local LaMa-family adapter."""

    def __init__(
        self,
        model_path: str | Path | None = None,
        descriptor: AdvancedInpaintDescriptor = ANIME_MANGA_LAMA_LARGE_JIT,
        device: str = "cpu",
    ):
        self.descriptor = descriptor
        self.model_path = Path(model_path or config.ADVANCED_ART_INPAINT_MODEL_PATH)
        self.device = device
        self._model = None
        self._gpu_session = None
        self.gpu_unavailable_reason: str | None = None
        self._lock = threading.Lock()
        self.last_load_seconds: float | None = None
        self._verified_file_key: tuple[int, int] | None = None
        self._verified_digest: str | None = None
        self.metrics = {
            "load_count": 0,
            "hash_count": 0,
            "hash_seconds": 0.0,
            "inference_count": 0,
            "inference_seconds": 0.0,
            "verify_count": 0,
            "hash_lookup_count": 0,
            "hash_cache_hit_count": 0,
            "hash_cache_miss_count": 0,
            "real_hash_compute_count": 0,
            "device_calls": {"directml": 0, "cpu": 0},
        }

    def available(self) -> bool:
        return self.model_path.exists()

    def verify_integrity(self) -> str:
        self.metrics["hash_lookup_count"] += 1
        if not self.model_path.exists():
            raise AdvancedInpaintUnavailable("MODEL_UNAVAILABLE")
        stat = self.model_path.stat()
        key = (int(stat.st_size), int(stat.st_mtime_ns))
        if key == self._verified_file_key and self._verified_digest:
            self.metrics["verify_count"] += 1
            self.metrics["hash_cache_hit_count"] += 1
            return self._verified_digest
        self.metrics["hash_cache_miss_count"] += 1
        hash_started = time.perf_counter()
        digest = _sha256_file(self.model_path)
        self.metrics["hash_count"] += 1
        self.metrics["real_hash_compute_count"] += 1
        self.metrics["hash_seconds"] += time.perf_counter() - hash_started
        expected = str(
            config.ADVANCED_ART_INPAINT_MODEL_SHA256
            or self.descriptor.expected_sha256
        ).lower()
        if digest.lower() != expected:
            raise AdvancedInpaintIntegrityError("MODEL_INTEGRITY_FAILED")
        self._verified_file_key = key
        self._verified_digest = digest.lower()
        self.metrics["verify_count"] += 1
        return self._verified_digest

    def load(self):
        with self._lock:
            if self._model is not None:
                return self._model
            digest = self.verify_integrity()
            started = time.perf_counter()
            if self.device == "cpu" and directml_enabled():
                # Exported from the verified .pt; any failure keeps the CPU model.
                try:
                    from komyst.clean.inpainting import lama_onnx

                    self._gpu_session = lama_onnx.DirectMLSession(
                        lama_onnx.ensure_onnx(self.model_path, digest))
                    self._model = self._gpu_session
                    self.last_load_seconds = time.perf_counter() - started
                    self.metrics["load_count"] += 1
                    return self._model
                except Exception as exc:  # noqa: BLE001 - GPU is an accelerator, never a requirement
                    self._gpu_session = None
                    self.gpu_unavailable_reason = type(exc).__name__
            try:
                import torch

                model = torch.jit.load(
                    str(self.model_path),
                    map_location=self.device,
                ).eval()
                self._model = model
                self.last_load_seconds = time.perf_counter() - started
                self.metrics["load_count"] += 1
                return self._model
            except Exception as exc:  # pragma: no cover - exact torch errors vary
                raise AdvancedInpaintUnavailable("MODEL_LOAD_FAILED") from exc

    def unload(self):
        with self._lock:
            self._model = None
            self._gpu_session = None

    def reconstruct(
        self,
        image_bgr: np.ndarray,
        mask: np.ndarray,
        *,
        debug_capture: dict | None = None,
    ) -> tuple[np.ndarray, dict]:
        """Return a clean image composited only inside ``mask``.

        ``mask > 0`` means REMOVE / RECONSTRUCT.

        ``debug_capture``, when given a dict, is populated with the raw model
        output (``pred_bgr``, at page size and location, uncomposited) and the
        context crop box, so a caller can compare RAW model output against the
        COMPOSITED result in the same offline run (#84F30 evidence).  This is
        opt-in and diagnostic only: normal callers pass nothing, inference and
        the returned ``composited``/``telemetry`` are unchanged either way, and
        nothing is persisted to disk unless the caller chooses to save it.
        """
        if image_bgr is None or mask is None:
            raise ValueError("invalid_image_or_mask")
        try:
            x, y, w, h, margin = _context_crop(mask, image_bgr.shape)
        except ValueError as exc:
            raise ValueError("invalid_image_or_mask") from exc
        if not memory_guard.allow("lama", config.LAMA_MIN_FREE_RAM_MB):
            raise AdvancedInpaintUnavailable("LOW_MEMORY")
        model = self.load()
        effective_device = "directml" if model is self._gpu_session else str(self.device)
        self.metrics["device_calls"][effective_device] = (
            self.metrics["device_calls"].get(effective_device, 0) + 1
        )

        if w * h > config.LAMA_MAX_CROP_PIXELS:
            raise AdvancedInpaintUnavailable("CROP_TOO_LARGE")
        crop_bgr = image_bgr[y : y + h, x : x + w]
        crop_mask = (mask[y : y + h, x : x + w] > 0).astype(np.uint8) * 255
        rgb = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2RGB)
        max_infer_side = max(256, int(getattr(config, "LAMA_MAX_INFER_SIDE", 896) or 896))
        infer_rgb = rgb
        infer_mask = crop_mask
        downscaled = False
        if max(h, w) > max_infer_side:
            scale = max_infer_side / float(max(h, w))
            infer_w = max(8, int(round(w * scale)))
            infer_h = max(8, int(round(h * scale)))
            infer_rgb = cv2.resize(rgb, (infer_w, infer_h), interpolation=cv2.INTER_AREA)
            # Conservative INTER_AREA coverage: any downscaled pixel whose averaging
            # footprint touched a masked full-res pixel is marked masked so text ink
            # or outline halo never bleeds into LaMa's unmasked context.
            infer_mask = (
                cv2.resize(crop_mask, (infer_w, infer_h), interpolation=cv2.INTER_AREA) > 0
            ).astype(np.uint8) * 255
            downscaled = True
        use_dml_buckets = model is self._gpu_session
        infer_orig_h, infer_orig_w = infer_rgb.shape[:2]
        if use_dml_buckets:
            target_h = _next_dml_bucket(infer_orig_h)
            target_w = _next_dml_bucket(infer_orig_w)
        else:
            target_h = ((infer_orig_h + 7) // 8) * 8
            target_w = ((infer_orig_w + 7) // 8) * 8
        padded_rgb, padded_mask = _pad_image_and_mask(infer_rgb, infer_mask, target_h, target_w)
        image_np = np.ascontiguousarray(padded_rgb.transpose((2, 0, 1)), dtype=np.float32)
        image_np *= np.float32(1.0 / 255.0)
        image_np = image_np[None]
        mask_np = np.ascontiguousarray(padded_mask > 0, dtype=np.float32)[None, None, :, :]
        started = time.perf_counter()
        if model is self._gpu_session:
            pred_rgb = model(image_np, mask_np)[0].transpose(1, 2, 0)
        else:
            import torch

            with torch.no_grad():
                pred = model(torch.from_numpy(image_np).to(self.device), torch.from_numpy(mask_np).to(self.device))
            pred_rgb = pred[0].permute(1, 2, 0).detach().cpu().numpy()
        inference_seconds = time.perf_counter() - started
        self.metrics["inference_count"] += 1
        self.metrics["inference_seconds"] += inference_seconds
        pred_rgb = np.clip(pred_rgb * 255, 0, 255).astype(np.uint8)
        pred_rgb = pred_rgb[:infer_orig_h, :infer_orig_w]
        if downscaled and (pred_rgb.shape[0] != h or pred_rgb.shape[1] != w):
            pred_rgb = cv2.resize(pred_rgb, (w, h), interpolation=cv2.INTER_CUBIC)
        pred_bgr = cv2.cvtColor(pred_rgb, cv2.COLOR_RGB2BGR)
        pred_bgr = _match_luminance_and_feather_crop(crop_bgr, pred_bgr, crop_mask, in_place=True)
        composited = image_bgr.copy()
        inside_crop = crop_mask > 0
        composited[y : y + h, x : x + w][inside_crop] = pred_bgr[inside_crop]
        if debug_capture is not None:
            raw_full = image_bgr.copy()
            raw_full[y : y + h, x : x + w] = pred_bgr
            debug_capture["raw_pred_bgr_full"] = raw_full
            debug_capture["raw_pred_bgr_crop"] = pred_bgr.copy()
            debug_capture["context_crop_xywh"] = [int(x), int(y), int(w), int(h)]
        telemetry = {
            "advanced_inpaint_used": True,
            "model_id": self.descriptor.model_id,
            "model_version": self.descriptor.model_version,
            "model_sha256": self.verify_integrity(),
            "model_hash_verified": True,
            "device": effective_device,
            "backend": "onnx_directml" if model is self._gpu_session else self.descriptor.backend,
            "inference_ms": int(round(inference_seconds * 1000)),
            "hash_count": int(self.metrics["hash_count"]),
            "hash_lookup_count": int(self.metrics["hash_lookup_count"]),
            "hash_cache_hit_count": int(self.metrics["hash_cache_hit_count"]),
            "hash_cache_miss_count": int(self.metrics["hash_cache_miss_count"]),
            "real_hash_compute_count": int(self.metrics["real_hash_compute_count"]),
            "hash_total_ms": int(round(self.metrics["hash_seconds"] * 1000)),
            "load_ms": (
                int(round(self.last_load_seconds * 1000))
                if self.last_load_seconds is not None else None
            ),
            "mask_semantics": "255/remove_reconstruct",
            "context_crop_xywh": [int(x), int(y), int(w), int(h)],
            "context_margin": int(margin),
            "infer_hw": [int(infer_orig_h), int(infer_orig_w)],
            "padded_hw": [int(padded_rgb.shape[0]), int(padded_rgb.shape[1])],
            "downscaled": bool(downscaled),
        }
        return composited, telemetry


_DEFAULT_INPAINTER: AdvancedArtInpainter | None = None


def get_default_inpainter() -> AdvancedArtInpainter:
    global _DEFAULT_INPAINTER
    if _DEFAULT_INPAINTER is None:
        _DEFAULT_INPAINTER = AdvancedArtInpainter()
    return _DEFAULT_INPAINTER


def reset_default_inpainter_for_tests():
    global _DEFAULT_INPAINTER
    _DEFAULT_INPAINTER = None


def _sha256_file(path: Path) -> str:
    with path.open("rb") as fh:
        if hasattr(hashlib, "file_digest"):
            return hashlib.file_digest(fh, "sha256").hexdigest()
        h = hashlib.sha256()
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
        return h.hexdigest()


def _norm_img(np_img: np.ndarray) -> np.ndarray:
    if len(np_img.shape) == 2:
        np_img = np_img[:, :, None]
    return np_img.transpose((2, 0, 1)).astype("float32") / 255.0


_LAMA_DML_BUCKETS = (256, 384, 512, 640, 768, 896)


def _next_dml_bucket(dim: int) -> int:
    for bucket in _LAMA_DML_BUCKETS:
        if dim <= bucket:
            return bucket
    return ((dim + 63) // 64) * 64


def _pad_to_dml_bucket(img: np.ndarray) -> tuple[np.ndarray, int, int]:
    h, w = img.shape[:2]
    target_h = _next_dml_bucket(h)
    target_w = _next_dml_bucket(w)
    ph = target_h - h
    pw = target_w - w
    if ph or pw:
        img = cv2.copyMakeBorder(img, 0, ph, 0, pw, cv2.BORDER_REFLECT)
    return img, h, w


def _pad_to_modulo(img: np.ndarray, mod: int) -> tuple[np.ndarray, int, int]:
    h, w = img.shape[:2]
    ph = (mod - h % mod) % mod
    pw = (mod - w % mod) % mod
    if ph or pw:
        img = cv2.copyMakeBorder(img, 0, ph, 0, pw, cv2.BORDER_REFLECT)
    return img, h, w


def _pad_image_and_mask(
    rgb: np.ndarray,
    mask: np.ndarray,
    target_h: int,
    target_w: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Pad image and mask to ``(target_h, target_w)`` without reflecting masked text.

    Uses ``BORDER_REFLECT_101`` for ``rgb`` and ``BORDER_CONSTANT(0)`` for ``mask``
    when the padded strip stays strictly inside the clean unmasked bottom/right
    border.  When padding exceeds the unmasked gap (e.g. a small crop padded to a
    256 px DirectML bucket), ``BORDER_REPLICATE`` is used for both so interior
    masked lettering is never mirrored back into LaMa's Fourier field.
    """
    h, w = rgb.shape[:2]
    ph = max(0, target_h - h)
    pw = max(0, target_w - w)
    if not ph and not pw:
        return rgb, mask
    mx, my, mw, mh = cv2.boundingRect(mask)
    bottom_gap = h - (my + mh) if mh else h
    right_gap = w - (mx + mw) if mw else w
    if ph <= bottom_gap and pw <= right_gap:
        padded_rgb = cv2.copyMakeBorder(rgb, 0, ph, 0, pw, cv2.BORDER_REFLECT_101)
        padded_mask = cv2.copyMakeBorder(mask, 0, ph, 0, pw, cv2.BORDER_CONSTANT, value=0)
    else:
        padded_rgb = cv2.copyMakeBorder(rgb, 0, ph, 0, pw, cv2.BORDER_REPLICATE)
        padded_mask = cv2.copyMakeBorder(mask, 0, ph, 0, pw, cv2.BORDER_REPLICATE)
    return padded_rgb, padded_mask


def _context_crop(mask: np.ndarray, image_shape) -> tuple[int, int, int, int, int]:
    # boundingRect scans the mask without allocating two index arrays per pixel.
    if mask.dtype == np.uint8:
        binary = mask
    elif mask.dtype == np.bool_:
        binary = mask.view(np.uint8)
    else:
        binary = (mask > 0).view(np.uint8)
    x0, y0, width, height = cv2.boundingRect(binary)
    if not width or not height:
        raise ValueError("empty_mask")
    x1, y1 = x0 + width, y0 + height
    span = max(width, height)
    # 48 px floor + 0.40x span gives small/medium masks richer real context (typically
    # within the same DirectML bucket), while keeping the 160 px cap so large crops do
    # not inflate VRAM/DirectML bucket size or force extra downscaling.
    margin = min(256, max(32, int(span * 0.45)))
    height, width = image_shape[:2]
    x0 = max(0, x0 - margin)
    y0 = max(0, y0 - margin)
    x1 = min(width, x1 + margin)
    y1 = min(height, y1 + margin)
    return x0, y0, x1 - x0, y1 - y0, margin


_RING_KERNEL_25 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (25, 25))
_KERNEL_7 = np.ones((7, 7), np.uint8)


def _match_luminance_and_feather_crop(
    crop_bgr: np.ndarray,
    pred_bgr: np.ndarray,
    crop_mask: np.ndarray,
    *,
    in_place: bool = False,
) -> np.ndarray:
    """Correct boundary tone/chroma drift and feather the inner mask edge.

    - Neutralizes warm/greenish chroma tint (A/B channels) when the surrounding
      12 px ring is monochrome grayscale (a_dev < 3.0 and b_dev < 3.0).
    - Shifts local tone along the 3 px inner/outer boundary ring in float32 BGR
      (scalar luminance on grayscale regions, per-channel BGR median on colored
      regions) to eliminate both luminance and chroma step seams without uint8
      LAB round-trip quantization loss.
    - Blends the 1..2 px inner edge of the mask using a Euclidean distance
      transform strictly inside ``crop_mask > 0`` when the boundary delta is
      within safe background tolerance (``<= 18.0``), so zero pixels outside
      the mask are modified and anti-aliased text halos are never blended back.
    """
    if crop_bgr.shape != pred_bgr.shape:
        return pred_bgr
    if crop_mask.dtype == np.uint8:
        binary_full = crop_mask
    elif crop_mask.dtype == np.bool_:
        binary_full = crop_mask.view(np.uint8)
    else:
        binary_full = (crop_mask > 0).view(np.uint8)
    bx, by, bw, bh = cv2.boundingRect(binary_full)
    if not bw or not bh:
        return pred_bgr
    # Largest spatial support is the 25x25 outer ring (radius 12 px) and 7x7 + 15x15
    # blur (radius 10 px), so a 20 px ROI around the mask is bit-exact and avoids
    # LAB conversion / blurs over the outer context margin.
    pad = 20
    ch, cw = crop_bgr.shape[:2]
    rx0, ry0 = max(0, bx - pad), max(0, by - pad)
    rx1, ry1 = min(cw, bx + bw + pad), min(ch, by + bh + pad)
    roi_crop = crop_bgr[ry0:ry1, rx0:rx1]
    roi_pred = pred_bgr[ry0:ry1, rx0:rx1].copy()
    inside = crop_mask[ry0:ry1, rx0:rx1] > 0
    mask_u8 = inside.view(np.uint8)
    outer_ring = (cv2.dilate(mask_u8, _RING_KERNEL_25) > 0) & ~inside
    if int(np.count_nonzero(outer_ring)) >= 32:
        orig_lab = cv2.cvtColor(roi_crop, cv2.COLOR_BGR2LAB)
        a_dev = float(np.mean(np.abs(orig_lab[:, :, 1][outer_ring].astype(np.float32) - 128.0)))
        b_dev = float(np.mean(np.abs(orig_lab[:, :, 2][outer_ring].astype(np.float32) - 128.0)))
        is_gray = a_dev < 3.0 and b_dev < 3.0
        if is_gray:
            pred_lab = cv2.cvtColor(roi_pred, cv2.COLOR_BGR2LAB)
            pred_a_dev = float(np.mean(np.abs(pred_lab[:, :, 1][inside].astype(np.float32) - 128.0)))
            pred_b_dev = float(np.mean(np.abs(pred_lab[:, :, 2][inside].astype(np.float32) - 128.0)))
            if pred_a_dev > a_dev + 1.0 or pred_b_dev > b_dev + 1.0:
                pred_lab[:, :, 1][inside] = 128
                pred_lab[:, :, 2][inside] = 128
                roi_pred = cv2.cvtColor(pred_lab, cv2.COLOR_LAB2BGR)
        near_outer = (cv2.dilate(mask_u8, _KERNEL_7) > 0) & ~inside
        near_inner = inside & ~(cv2.erode(mask_u8, _KERNEL_7) > 0)
        if int(np.count_nonzero(near_outer)) >= 24 and int(np.count_nonzero(near_inner)) >= 24:
            outer_f = near_outer.astype(np.float32)
            inner_f = near_inner.astype(np.float32)
            outer_sup = cv2.blur(outer_f, (15, 15))
            inner_sup = cv2.blur(inner_f, (15, 15))
            paired = near_inner & (outer_sup > 0.05) & (inner_sup > 0.05)
            if int(np.count_nonzero(paired)) >= 24:
                pred_f = roi_pred.astype(np.float32)
                crop_f = roi_crop.astype(np.float32)
                outer_denom = outer_sup[paired]
                inner_denom = inner_sup[paired]
                if is_gray:
                    out_m = cv2.blur(crop_f.mean(axis=2) * outer_f, (15, 15))[paired] / outer_denom
                    in_m = cv2.blur(pred_f.mean(axis=2) * inner_f, (15, 15))[paired] / inner_denom
                    delta = float(np.median(out_m - in_m))
                    if 0.8 <= abs(delta) <= 18.0:
                        pred_f[inside] = np.clip(pred_f[inside] + delta, 0.0, 255.0)
                        roi_pred = np.rint(pred_f).astype(np.uint8)
                else:
                    out_blur = cv2.blur(crop_f * outer_f[..., None], (15, 15))[paired] / outer_denom[:, None]
                    in_blur = cv2.blur(pred_f * inner_f[..., None], (15, 15))[paired] / inner_denom[:, None]
                    medians = np.median(out_blur - in_blur, axis=0)
                    deltas = np.where((np.abs(medians) >= 0.8) & (np.abs(medians) <= 18.0), medians, 0.0).astype(np.float32)
                    if np.any(deltas != 0.0):
                        pred_f[inside] = np.clip(pred_f[inside] + deltas, 0.0, 255.0)
                        roi_pred = np.rint(pred_f).astype(np.uint8)

    dist_in = cv2.distanceTransform(mask_u8, cv2.DIST_L2, 3)
    feather_px = 2.0
    edge_band = inside & (dist_in > 0) & (dist_in < feather_px)
    if np.any(edge_band):
        edge_crop = roi_crop[edge_band].astype(np.float32)
        edge_pred = roi_pred[edge_band].astype(np.float32)
        diff = np.max(np.abs(edge_crop - edge_pred), axis=1)
        safe_local = diff <= 18.0
        if np.any(safe_local):
            alpha = np.clip(dist_in[edge_band][safe_local] / feather_px, 0.35, 1.0)[:, None]
            blended = edge_pred[safe_local] * alpha + edge_crop[safe_local] * (1.0 - alpha)
            safe_edge = np.zeros_like(edge_band)
            safe_edge[edge_band] = safe_local
            roi_pred[safe_edge] = np.clip(np.rint(blended), 0, 255).astype(np.uint8)
    result = pred_bgr if in_place else pred_bgr.copy()
    result[ry0:ry1, rx0:rx1] = roi_pred
    return result
