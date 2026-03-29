"""Tier 1: Fast OpenCV heuristics — blur, exposure, resolution."""

import cv2
import numpy as np

from ..config import settings


def analyze_tier1(
    image_data: bytes,
    original_width: int | None = None,
    original_height: int | None = None,
) -> dict:
    """Analyze a single image for blur, exposure, and resolution.

    Returns dict with 'scores', 'classification', and 'reason'.
    """
    if not image_data:
        return {
            "scores": {"blur_score": 0, "exposure_score": 128},
            "classification": "maybe",
            "reason": "could not decode image",
        }

    # Decode image from bytes
    arr = np.frombuffer(image_data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)

    if img is None:
        return {
            "scores": {"blur_score": 0, "exposure_score": 128},
            "classification": "maybe",
            "reason": "could not decode image",
        }

    # Resize to max 512px for speed
    h, w = img.shape[:2]
    if max(h, w) > 512:
        scale = 512 / max(h, w)
        img = cv2.resize(img, (int(w * scale), int(h * scale)))

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # ── Blur detection (Laplacian variance) ──
    blur_score = cv2.Laplacian(gray, cv2.CV_64F).var()

    # ── Exposure (mean brightness) ──
    exposure_score = float(gray.mean())

    # ── Resolution check (from original dimensions) ──
    orig_w = original_width or w
    orig_h = original_height or h
    resolution = orig_w * orig_h

    # ── Screenshot detection ──
    is_screenshot = _detect_screenshot(img, orig_w, orig_h)

    # ── Classification ──
    reasons = []
    classification = "maybe"

    if blur_score < settings.blur_threshold * 0.4:
        # Very blurry — auto delete
        classification = "delete"
        reasons.append(f"very blurry ({blur_score:.0f})")
    elif blur_score < settings.blur_threshold:
        reasons.append(f"blurry ({blur_score:.0f})")

    if exposure_score < settings.dark_threshold:
        classification = "delete"
        reasons.append(f"too dark ({exposure_score:.0f})")
    elif exposure_score > settings.bright_threshold:
        classification = "delete"
        reasons.append(f"blown out ({exposure_score:.0f})")

    if resolution < settings.min_resolution:
        classification = "delete"
        reasons.append(f"tiny ({orig_w}x{orig_h})")

    if is_screenshot:
        reasons.append("screenshot")

    return {
        "scores": {
            "blur_score": round(blur_score, 2),
            "exposure_score": round(exposure_score, 2),
        },
        "classification": classification,
        "reason": "; ".join(reasons) if reasons else None,
    }


def _detect_screenshot(img: np.ndarray, orig_w: int, orig_h: int) -> bool:
    """Heuristic screenshot detection based on resolution and color uniformity."""
    # Common phone screenshot resolutions (portrait)
    screenshot_resolutions = {
        (1170, 2532), (1179, 2556), (1290, 2796),  # iPhone 14/15/16 series
        (1080, 1920), (1080, 2340), (1080, 2400),  # Android common
        (1440, 2560), (1440, 3200), (1440, 3120),  # Android QHD
        (1284, 2778), (1242, 2688),  # Older iPhones
    }

    # Check both orientations
    dims = (orig_w, orig_h)
    dims_flip = (orig_h, orig_w)
    if dims not in screenshot_resolutions and dims_flip not in screenshot_resolutions:
        return False

    # Check for uniform color bars (status bar / nav bar)
    h = img.shape[0]
    top_strip = img[:max(1, h // 20), :]
    bottom_strip = img[-max(1, h // 20):, :]

    top_var = np.std(top_strip)
    bottom_var = np.std(bottom_strip)

    return top_var < 15 or bottom_var < 15
