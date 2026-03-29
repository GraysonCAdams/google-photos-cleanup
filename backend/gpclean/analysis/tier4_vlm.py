"""Tier 4: Vision Language Model analysis for borderline photos.

Uses mlx-vlm (Apple Silicon native) with a quantized Qwen2.5-VL model
to provide human-like reasoning about whether a photo is worth keeping.

Only runs on photos classified as 'maybe' by Tier 3.
"""

import base64
import io
import json
import logging
import re
from typing import Any

from PIL import Image

from ..config import settings

logger = logging.getLogger(__name__)

# ── Lazy-loaded model ──

_model = None
_processor = None

VLM_PROMPT = """You are a photo library cleanup assistant. Analyze this photo and decide if it's worth keeping in someone's personal photo library.

Rate it on a scale of 1-10:
- 1-3: DELETE — blurry, accidental shot, meaningless (random floor/wall/pocket shot), unreadable screenshot, duplicate-quality, extreme under/overexposure, unflattering/useless
- 4-6: UNCERTAIN — mediocre quality but could have personal value, average scenic photo, casual/candid that might matter to someone
- 7-10: KEEP — good composition, memorable moment, people who matter, important document, creative/artistic shot, travel landmark, milestone event

Consider: Is this something that would bring joy or serve a purpose if seen again in 5 years? If not, it's probably not worth the storage.

Respond with ONLY a JSON object on a single line, no markdown:
{"score": <1-10>, "reason": "<brief 5-10 word reason>", "verdict": "<delete|maybe|keep>"}"""


def _load_model():
    """Load the VLM model. Call once, reuse across requests."""
    global _model, _processor

    if _model is not None:
        return

    try:
        from mlx_vlm import load
        model_name = settings.vlm_model
        logger.info(f"Loading VLM: {model_name}")
        _model, _processor = load(model_name)
        logger.info("VLM loaded successfully")
    except ImportError:
        logger.error("mlx-vlm not installed. Install with: pip install mlx-vlm")
        raise
    except Exception as e:
        logger.error(f"Failed to load VLM: {e}")
        raise


def unload_model():
    """Free memory by unloading the VLM."""
    global _model, _processor
    _model = None
    _processor = None
    logger.info("VLM unloaded")


def analyze_single(image_data: bytes) -> dict[str, Any]:
    """Analyze a single image with the VLM.

    Returns {'vlm_score': int, 'vlm_reason': str, 'vlm_verdict': str}
    or empty dict on failure.
    """
    _load_model()

    try:
        from mlx_vlm import generate
        from mlx_vlm.utils import load_image_processor

        # Convert image bytes to PIL
        img = Image.open(io.BytesIO(image_data)).convert("RGB")

        # Resize to reasonable size for the VLM (saves memory/time)
        max_dim = 1024
        if max(img.size) > max_dim:
            ratio = max_dim / max(img.size)
            img = img.resize((int(img.width * ratio), int(img.height * ratio)), Image.LANCZOS)

        # Save to temp buffer as the generate function may expect a file path
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
        buf.seek(0)

        # Use mlx-vlm generate
        # The API varies by version — try the standard approach
        response = generate(
            _model,
            _processor,
            VLM_PROMPT,
            [img],
            max_tokens=100,
            temperature=0.1,
        )

        return _parse_vlm_response(response)

    except Exception as e:
        logger.warning(f"VLM analysis failed: {e}")
        return {}


def _parse_vlm_response(response: str) -> dict[str, Any]:
    """Parse the VLM's JSON response, handling common formatting issues."""
    text = response.strip()

    # Try to find JSON in the response
    # The model might wrap it in markdown code blocks
    json_match = re.search(r'\{[^}]+\}', text)
    if not json_match:
        logger.warning(f"No JSON found in VLM response: {text[:200]}")
        return {"vlm_reason": text[:200]}

    try:
        data = json.loads(json_match.group())
        result: dict[str, Any] = {}

        if "score" in data:
            score = int(data["score"])
            result["vlm_score"] = max(1, min(10, score))

        if "reason" in data:
            result["vlm_reason"] = str(data["reason"])[:200]

        if "verdict" in data:
            verdict = str(data["verdict"]).lower()
            if verdict in ("delete", "maybe", "keep"):
                result["vlm_verdict"] = verdict

        return result

    except (json.JSONDecodeError, ValueError, KeyError) as e:
        logger.warning(f"Failed to parse VLM JSON: {e} — raw: {text[:200]}")
        return {"vlm_reason": text[:200]}


def classify_by_vlm(vlm_result: dict[str, Any]) -> tuple[str, str | None]:
    """Classify based on VLM output.

    Returns (classification, reason).
    """
    if not vlm_result:
        return "maybe", "VLM analysis failed"

    verdict = vlm_result.get("vlm_verdict")
    reason = vlm_result.get("vlm_reason")
    score = vlm_result.get("vlm_score")

    if verdict:
        return verdict, reason

    # Fall back to score-based classification
    if score is not None:
        if score <= 3:
            return "delete", reason
        elif score >= 7:
            return "keep", reason

    return "maybe", reason


def analyze_batch(images: dict[str, bytes]) -> dict[str, dict[str, Any]]:
    """Analyze a batch of images with the VLM.

    Returns {media_key: {vlm_score, vlm_reason, vlm_verdict}}.
    """
    results: dict[str, dict[str, Any]] = {}

    for media_key, image_data in images.items():
        results[media_key] = analyze_single(image_data)
        logger.info(f"VLM analyzed {media_key}: {results[media_key].get('vlm_verdict', '?')}")

    return results
