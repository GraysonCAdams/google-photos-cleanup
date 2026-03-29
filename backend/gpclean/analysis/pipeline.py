"""Tiered analysis pipeline orchestrator.

Tier 1: OpenCV heuristics (blur, exposure, resolution)  — always runs
Tier 2: Perceptual hash dedup                           — always runs
Tier 3: TOPIQ + NIMA quality scoring (pyiqa on MPS)     — runs if pyiqa installed
Tier 4: Vision LLM (mlx-vlm)                            — optional, only on 'maybe' photos
"""

import logging

from ..config import settings
from ..db import update_scores
from ..models import PhotoMeta, PhotoScore

logger = logging.getLogger(__name__)

# Feature flags for optional tiers
_has_pyiqa: bool | None = None
_has_mlx_vlm: bool | None = None


def _check_pyiqa() -> bool:
    global _has_pyiqa
    if _has_pyiqa is None:
        try:
            import pyiqa  # noqa: F401
            import torch  # noqa: F401
            _has_pyiqa = True
        except ImportError:
            _has_pyiqa = False
            logger.info("pyiqa/torch not installed — Tier 3 IQA disabled")
    return _has_pyiqa


def _check_mlx_vlm() -> bool:
    global _has_mlx_vlm
    if _has_mlx_vlm is None:
        try:
            import mlx_vlm  # noqa: F401
            _has_mlx_vlm = True
        except ImportError:
            _has_mlx_vlm = False
            logger.info("mlx-vlm not installed — Tier 4 VLM disabled")
    return _has_mlx_vlm


async def run_pipeline(items: list[PhotoMeta]) -> list[PhotoScore]:
    """Run analysis on items without thumbnails (metadata-only registration)."""
    results = []
    for item in items:
        results.append(PhotoScore(
            media_key=item.media_key,
            classification="maybe",
            scores={},
            reason="awaiting thumbnail analysis",
        ))
    return results


async def run_pipeline_with_thumbnails(
    items: list[PhotoMeta],
    thumbnails: dict[str, bytes],
) -> list[PhotoScore]:
    """Run full tiered analysis with thumbnail image data."""
    from .tier1_opencv import analyze_tier1
    from .tier2_dedup import find_duplicates_in_batch

    results: list[PhotoScore] = []
    # Collect per-item state for later tiers
    item_state: dict[str, dict] = {}

    # ────────────────────────────────────────────
    # Tier 1: OpenCV heuristics (always runs)
    # ────────────────────────────────────────────
    for item in items:
        thumb_data = thumbnails.get(item.media_key)
        scores: dict = {}
        classification = "maybe"
        reason: str | None = None

        if thumb_data:
            t1 = analyze_tier1(thumb_data, item.res_width, item.res_height)
            scores.update(t1["scores"])
            if t1["classification"] == "delete":
                classification = "delete"
                reason = t1["reason"]
            elif t1["reason"]:
                reason = t1["reason"]

        item_state[item.media_key] = {
            "scores": scores,
            "classification": classification,
            "reason": reason,
            "tier_reached": 1,
        }

    # ────────────────────────────────────────────
    # Tier 2: Perceptual hash dedup (always runs)
    # ────────────────────────────────────────────
    dedup_results = find_duplicates_in_batch(items, thumbnails)
    for media_key, dedup_info in dedup_results.items():
        state = item_state.get(media_key)
        if not state:
            continue
        if dedup_info.get("phash"):
            state["scores"]["phash"] = dedup_info["phash"]
        if dedup_info.get("classification") == "duplicate":
            state["classification"] = "duplicate"
            state["reason"] = "duplicate detected"
        state["tier_reached"] = 2
        # Persist dedup columns immediately
        update_scores(media_key, {
            k: v for k, v in dedup_info.items() if v is not None
        })

    # ────────────────────────────────────────────
    # Tier 3: TOPIQ + NIMA IQA (if available)
    # ────────────────────────────────────────────
    if _check_pyiqa():
        from .tier3_iqa import score_batch, classify_by_iqa, compute_combined_score

        # Only score items not already classified as 'delete' or 'duplicate'
        iqa_candidates = {
            mk: thumbnails[mk]
            for mk, st in item_state.items()
            if st["classification"] in ("maybe",) and mk in thumbnails
        }

        if iqa_candidates:
            logger.info(f"Tier 3: scoring {len(iqa_candidates)} photos with TOPIQ + NIMA")
            iqa_scores = score_batch(iqa_candidates)

            for media_key, scores_dict in iqa_scores.items():
                state = item_state[media_key]
                state["scores"].update({
                    k: v for k, v in scores_dict.items() if v is not None
                })

                iqa_cls, iqa_reason = classify_by_iqa(
                    scores_dict.get("topiq_score"),
                    scores_dict.get("nima_score"),
                )
                # Tier 3 can promote to keep or demote to delete
                if iqa_cls in ("keep", "delete"):
                    state["classification"] = iqa_cls
                    if iqa_reason:
                        state["reason"] = iqa_reason

                state["tier_reached"] = 3

        # Compute combined scores for ALL items (including those skipped by T3)
        for media_key, state in item_state.items():
            combined = compute_combined_score(
                state["scores"].get("topiq_score"),
                state["scores"].get("nima_score"),
                state["scores"].get("blur_score"),
            )
            state["scores"]["combined_score"] = combined
    else:
        # No pyiqa — use blur-only combined score
        for state in item_state.values():
            blur = state["scores"].get("blur_score")
            state["scores"]["combined_score"] = round(
                min((blur or 50.0) / 200.0, 1.0), 4
            )

    # ────────────────────────────────────────────
    # Tier 4: Vision LLM (optional, only 'maybe')
    # ────────────────────────────────────────────
    if settings.vlm_enabled and _check_mlx_vlm():
        from .tier4_vlm import analyze_batch as vlm_analyze_batch, classify_by_vlm

        vlm_candidates = {
            mk: thumbnails[mk]
            for mk, st in item_state.items()
            if st["classification"] == "maybe" and mk in thumbnails
        }

        if vlm_candidates:
            logger.info(f"Tier 4: VLM analyzing {len(vlm_candidates)} borderline photos")
            vlm_results = vlm_analyze_batch(vlm_candidates)

            for media_key, vlm_data in vlm_results.items():
                state = item_state[media_key]
                vlm_cls, vlm_reason = classify_by_vlm(vlm_data)
                if vlm_cls in ("keep", "delete"):
                    state["classification"] = vlm_cls
                if vlm_reason:
                    state["reason"] = vlm_reason
                state["scores"]["vlm_reason"] = vlm_data.get("vlm_reason")
                state["tier_reached"] = 4

    # ────────────────────────────────────────────
    # Persist all scores to DB and build results
    # ────────────────────────────────────────────
    for item in items:
        state = item_state.get(item.media_key, {
            "scores": {},
            "classification": "maybe",
            "reason": None,
            "tier_reached": 0,
        })

        db_scores = {
            "classification": state["classification"],
            "tier_reached": state["tier_reached"],
            "combined_score": state["scores"].get("combined_score"),
            "blur_score": state["scores"].get("blur_score"),
            "exposure_score": state["scores"].get("exposure_score"),
            "topiq_score": state["scores"].get("topiq_score"),
            "nima_score": state["scores"].get("nima_score"),
            "vlm_reason": state["scores"].get("vlm_reason"),
        }
        # Filter out None values for the update
        db_scores = {k: v for k, v in db_scores.items() if v is not None}
        update_scores(item.media_key, db_scores)

        results.append(PhotoScore(
            media_key=item.media_key,
            classification=state["classification"],
            scores={k: v for k, v in state["scores"].items() if v is not None},
            reason=state["reason"],
        ))

    return results
