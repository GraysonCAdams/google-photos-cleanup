"""Tier 3: Neural Image Quality Assessment — TOPIQ + NIMA on MPS/CPU.

Uses pyiqa for state-of-the-art no-reference quality scoring.
- TOPIQ-NR: technical quality (0-1, higher = better)
- NIMA: aesthetic quality (1-10 mean opinion score, higher = better)

Models are loaded once and reused across batches.
"""

import io
import logging
from typing import Any

import numpy as np
from PIL import Image

from ..config import settings

# torch is optional — imported lazily
torch = None

logger = logging.getLogger(__name__)

# ── Lazy-loaded singleton models ──

_topiq_model = None
_nima_model = None
_device = None


def _ensure_torch():
    global torch
    if torch is None:
        import importlib
        torch = importlib.import_module("torch")


def _get_device():
    global _device
    _ensure_torch()
    if _device is None:
        if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            _device = torch.device("mps")
            logger.info("Tier 3 IQA using MPS (Metal GPU)")
        else:
            _device = torch.device("cpu")
            logger.info("Tier 3 IQA using CPU")
    return _device


def _get_topiq():
    global _topiq_model
    if _topiq_model is None:
        import pyiqa
        device = _get_device()
        _topiq_model = pyiqa.create_metric("topiq_nr", device=device)
        logger.info("TOPIQ-NR model loaded")
    return _topiq_model


def _get_nima():
    global _nima_model
    if _nima_model is None:
        import pyiqa
        device = _get_device()
        _nima_model = pyiqa.create_metric("nima", device=device)
        logger.info("NIMA model loaded")
    return _nima_model


def unload_models():
    """Free GPU memory by unloading IQA models."""
    global _topiq_model, _nima_model
    _topiq_model = None
    _nima_model = None
    if torch is not None and hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        torch.mps.empty_cache()
    logger.info("IQA models unloaded")


def _image_to_tensor(image_data: bytes, size: int = 384):
    """Convert raw image bytes to a normalized tensor suitable for pyiqa."""
    _ensure_torch()
    try:
        img = Image.open(io.BytesIO(image_data)).convert("RGB")
        # Resize to model's expected input — TOPIQ uses 384x384
        img = img.resize((size, size), Image.LANCZOS)
        arr = np.array(img, dtype=np.float32) / 255.0
        # HWC -> CHW, add batch dim
        tensor = torch.from_numpy(arr).permute(2, 0, 1).unsqueeze(0)
        return tensor.to(_get_device())
    except Exception as e:
        logger.warning(f"Failed to convert image to tensor: {e}")
        return None


def score_single(image_data: bytes) -> dict[str, float | None]:
    """Score a single image with TOPIQ and NIMA.

    Returns {'topiq_score': float|None, 'nima_score': float|None}.
    """
    _ensure_torch()
    tensor = _image_to_tensor(image_data)
    if tensor is None:
        return {"topiq_score": None, "nima_score": None}

    topiq_score = None
    nima_score = None

    try:
        topiq = _get_topiq()
        with torch.no_grad():
            topiq_score = float(topiq(tensor).item())
    except Exception as e:
        logger.warning(f"TOPIQ scoring failed: {e}")

    try:
        nima = _get_nima()
        with torch.no_grad():
            nima_score = float(nima(tensor).item())
    except Exception as e:
        logger.warning(f"NIMA scoring failed: {e}")

    return {
        "topiq_score": round(topiq_score, 4) if topiq_score is not None else None,
        "nima_score": round(nima_score, 4) if nima_score is not None else None,
    }


def score_batch(images: dict[str, bytes]) -> dict[str, dict[str, float | None]]:
    """Score a batch of images. Returns {media_key: {topiq_score, nima_score}}.

    Processes images one at a time through the models (batched GPU inference
    with pyiqa is unreliable across varying input sizes).
    """
    results: dict[str, dict[str, float | None]] = {}

    for media_key, image_data in images.items():
        results[media_key] = score_single(image_data)

    return results


def classify_by_iqa(
    topiq_score: float | None,
    nima_score: float | None,
) -> tuple[str, str | None]:
    """Classify a photo based on TOPIQ and NIMA scores.

    Returns (classification, reason).
    """
    if topiq_score is None and nima_score is None:
        return "maybe", "IQA scoring failed"

    reasons = []

    # Use available scores for classification
    topiq_bad = topiq_score is not None and topiq_score < settings.topiq_delete_threshold
    topiq_good = topiq_score is not None and topiq_score > settings.topiq_keep_threshold
    nima_bad = nima_score is not None and nima_score < settings.nima_delete_threshold
    nima_good = nima_score is not None and nima_score > settings.nima_keep_threshold

    if topiq_bad and nima_bad:
        if topiq_score is not None:
            reasons.append(f"low quality (TOPIQ {topiq_score:.2f})")
        if nima_score is not None:
            reasons.append(f"poor aesthetics (NIMA {nima_score:.1f})")
        return "delete", "; ".join(reasons)

    if topiq_good and nima_good:
        return "keep", None

    # One dimension is weak
    if topiq_bad or nima_bad:
        if topiq_bad and topiq_score is not None:
            reasons.append(f"low quality (TOPIQ {topiq_score:.2f})")
        if nima_bad and nima_score is not None:
            reasons.append(f"poor aesthetics (NIMA {nima_score:.1f})")
        return "maybe", "; ".join(reasons) if reasons else None

    return "maybe", None


def compute_combined_score(
    topiq_score: float | None,
    nima_score: float | None,
    blur_score: float | None = None,
) -> float:
    """Compute a single 0-1 combined quality score.

    Weighted blend: 40% TOPIQ, 40% NIMA (normalized to 0-1), 20% blur.
    """
    components = []
    weights = []

    if topiq_score is not None:
        components.append(topiq_score)  # already 0-1
        weights.append(0.4)

    if nima_score is not None:
        components.append(nima_score / 10.0)  # normalize 1-10 to 0-1
        weights.append(0.4)

    if blur_score is not None:
        # Blur: higher = sharper. Normalize: 200+ = perfect 1.0, 0 = 0.0
        normalized_blur = min(blur_score / 200.0, 1.0)
        components.append(normalized_blur)
        weights.append(0.2)

    if not components:
        return 0.5  # no data = middle score

    # Weighted average
    total_weight = sum(weights)
    combined = sum(c * w for c, w in zip(components, weights)) / total_weight
    return round(combined, 4)
