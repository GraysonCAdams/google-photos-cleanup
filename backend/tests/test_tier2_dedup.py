"""Tests for Tier 2: Perceptual hash deduplication."""

from gpclean.analysis.tier2_dedup import compute_phash, find_duplicates_in_batch
from gpclean.db import upsert_photos
from gpclean.models import PhotoMeta


class TestPerceptualHash:
    def test_hash_returns_hex_string(self, sharp_photo):
        h = compute_phash(sharp_photo)
        assert h is not None
        assert len(h) == 16  # 64-bit phash = 16 hex chars

    def test_identical_images_same_hash(self, sharp_photo):
        h1 = compute_phash(sharp_photo)
        h2 = compute_phash(sharp_photo)
        assert h1 == h2

    def test_different_images_different_hash(self, sharp_photo, blurry_photo):
        h1 = compute_phash(sharp_photo)
        h2 = compute_phash(blurry_photo)
        assert h1 != h2

    def test_corrupt_data_returns_none(self):
        assert compute_phash(b"not an image") is None

    def test_near_duplicates_close_hash(self, duplicate_pair):
        import imagehash
        img_a, img_b = duplicate_pair
        h1 = imagehash.hex_to_hash(compute_phash(img_a))
        h2 = imagehash.hex_to_hash(compute_phash(img_b))
        distance = h1 - h2
        assert distance <= 10  # within dedup threshold


class TestDuplicateDetection:
    def test_duplicate_pair_grouped(self, duplicate_pair):
        img_a, img_b = duplicate_pair
        items = [
            PhotoMeta(media_key="photo_a", dedup_key="dk_a", res_width=800, res_height=600),
            PhotoMeta(media_key="photo_b", dedup_key="dk_b", res_width=800, res_height=600),
        ]
        # Register in DB first
        upsert_photos([i.model_dump() for i in items])

        thumbs = {"photo_a": img_a, "photo_b": img_b}
        results = find_duplicates_in_batch(items, thumbs)

        # At least one should have a duplicate_group_id
        has_group = any(r.get("duplicate_group_id") for r in results.values())
        assert has_group

    def test_unique_photos_not_grouped(self, sharp_photo, blurry_photo):
        items = [
            PhotoMeta(media_key="unique_a", dedup_key="dk_ua", res_width=800, res_height=600),
            PhotoMeta(media_key="unique_b", dedup_key="dk_ub", res_width=800, res_height=600),
        ]
        upsert_photos([i.model_dump() for i in items])

        thumbs = {"unique_a": sharp_photo, "unique_b": blurry_photo}
        results = find_duplicates_in_batch(items, thumbs)

        grouped = [r for r in results.values() if r.get("duplicate_group_id")]
        assert len(grouped) == 0

    def test_favorite_wins_best_in_group(self, duplicate_pair):
        img_a, img_b = duplicate_pair
        items = [
            PhotoMeta(media_key="fav_a", dedup_key="dk_fa", res_width=800, res_height=600, is_favorite=True),
            PhotoMeta(media_key="fav_b", dedup_key="dk_fb", res_width=1600, res_height=1200, is_favorite=False),
        ]
        upsert_photos([i.model_dump() for i in items])

        thumbs = {"fav_a": img_a, "fav_b": img_b}
        results = find_duplicates_in_batch(items, thumbs)

        # fav_b should be the duplicate (not best), despite higher resolution
        b_result = results.get("fav_b", {})
        if b_result.get("duplicate_group_id"):
            assert b_result.get("classification") == "duplicate"

    def test_no_thumbnails_no_crash(self):
        items = [PhotoMeta(media_key="no_thumb")]
        results = find_duplicates_in_batch(items, {})
        assert isinstance(results, dict)
