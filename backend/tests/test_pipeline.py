"""Tests for the full tiered analysis pipeline."""

import pytest

from gpclean.analysis.pipeline import run_pipeline, run_pipeline_with_thumbnails
from gpclean.db import get_photo, upsert_photos
from gpclean.models import PhotoMeta


@pytest.fixture()
def _seed_items():
    """Pre-register items in the DB so the pipeline can update them."""
    items = [
        {"media_key": "pipe_sharp", "res_width": 800, "res_height": 600},
        {"media_key": "pipe_blurry", "res_width": 800, "res_height": 600},
        {"media_key": "pipe_dark", "res_width": 800, "res_height": 600},
        {"media_key": "pipe_tiny", "res_width": 50, "res_height": 50},
    ]
    upsert_photos(items)


class TestRunPipelineMetadataOnly:
    @pytest.mark.asyncio
    async def test_returns_maybe_without_thumbnails(self):
        items = [PhotoMeta(media_key="meta_only")]
        results = await run_pipeline(items)
        assert len(results) == 1
        assert results[0].classification == "maybe"


class TestRunPipelineWithThumbnails:
    @pytest.mark.asyncio
    async def test_sharp_photo_not_deleted(self, _seed_items, sharp_photo):
        items = [PhotoMeta(media_key="pipe_sharp", res_width=800, res_height=600)]
        results = await run_pipeline_with_thumbnails(items, {"pipe_sharp": sharp_photo})
        assert len(results) == 1
        assert results[0].classification != "delete"

        # Check DB was updated
        photo = get_photo("pipe_sharp")
        assert photo["tier_reached"] >= 1
        assert photo["blur_score"] is not None

    @pytest.mark.asyncio
    async def test_blurry_photo_deleted(self, _seed_items, blurry_photo):
        items = [PhotoMeta(media_key="pipe_blurry", res_width=800, res_height=600)]
        results = await run_pipeline_with_thumbnails(items, {"pipe_blurry": blurry_photo})
        result = results[0]
        # Blurry should be flagged by Tier 1
        assert result.classification == "delete" or "blurry" in (result.reason or "").lower()

    @pytest.mark.asyncio
    async def test_dark_photo_deleted(self, _seed_items, dark_photo):
        items = [PhotoMeta(media_key="pipe_dark", res_width=800, res_height=600)]
        results = await run_pipeline_with_thumbnails(items, {"pipe_dark": dark_photo})
        assert results[0].classification == "delete"
        assert "dark" in (results[0].reason or "").lower()

    @pytest.mark.asyncio
    async def test_tiny_photo_deleted(self, _seed_items, tiny_photo):
        items = [PhotoMeta(media_key="pipe_tiny", res_width=50, res_height=50)]
        results = await run_pipeline_with_thumbnails(items, {"pipe_tiny": tiny_photo})
        assert results[0].classification == "delete"

    @pytest.mark.asyncio
    async def test_missing_thumbnail_does_not_crash(self, _seed_items):
        items = [PhotoMeta(media_key="pipe_sharp", res_width=800, res_height=600)]
        results = await run_pipeline_with_thumbnails(items, {})  # no thumbnails
        assert len(results) == 1
        assert results[0].classification == "maybe"

    @pytest.mark.asyncio
    async def test_combined_score_persisted(self, _seed_items, sharp_photo):
        items = [PhotoMeta(media_key="pipe_sharp", res_width=800, res_height=600)]
        await run_pipeline_with_thumbnails(items, {"pipe_sharp": sharp_photo})
        photo = get_photo("pipe_sharp")
        assert photo["combined_score"] is not None
        assert 0.0 <= photo["combined_score"] <= 1.0

    @pytest.mark.asyncio
    async def test_batch_of_mixed_quality(self, _seed_items, sharp_photo, blurry_photo, dark_photo):
        items = [
            PhotoMeta(media_key="pipe_sharp", res_width=800, res_height=600),
            PhotoMeta(media_key="pipe_blurry", res_width=800, res_height=600),
            PhotoMeta(media_key="pipe_dark", res_width=800, res_height=600),
        ]
        thumbs = {
            "pipe_sharp": sharp_photo,
            "pipe_blurry": blurry_photo,
            "pipe_dark": dark_photo,
        }
        results = await run_pipeline_with_thumbnails(items, thumbs)
        assert len(results) == 3

        by_key = {r.media_key: r for r in results}
        # Dark should definitely be delete
        assert by_key["pipe_dark"].classification == "delete"

    @pytest.mark.asyncio
    async def test_duplicate_detection_in_pipeline(self, duplicate_pair):
        img_a, img_b = duplicate_pair
        items = [
            PhotoMeta(media_key="dup_a", dedup_key="dka", res_width=800, res_height=600),
            PhotoMeta(media_key="dup_b", dedup_key="dkb", res_width=800, res_height=600),
        ]
        upsert_photos([i.model_dump() for i in items])
        thumbs = {"dup_a": img_a, "dup_b": img_b}
        results = await run_pipeline_with_thumbnails(items, thumbs)

        classifications = {r.media_key: r.classification for r in results}
        # At least one should be marked as duplicate
        assert "duplicate" in classifications.values()
