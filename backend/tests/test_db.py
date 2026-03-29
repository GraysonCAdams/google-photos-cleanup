"""Tests for SQLite database operations."""

from gpclean.db import (
    get_duplicate_groups,
    get_photo,
    get_photos,
    get_stats,
    set_user_override,
    update_scores,
    upsert_photos,
)


class TestUpsertPhotos:
    def test_insert_new_photo(self):
        count = upsert_photos([{
            "media_key": "mk1",
            "dedup_key": "dk1",
            "thumb_url": "https://example.com/thumb",
            "res_width": 1920,
            "res_height": 1080,
            "timestamp": 1700000000,
            "filename": "photo.jpg",
            "is_favorite": False,
            "is_archived": False,
        }])
        assert count == 1

        photo = get_photo("mk1")
        assert photo is not None
        assert photo["res_width"] == 1920
        assert photo["filename"] == "photo.jpg"

    def test_upsert_updates_existing(self):
        upsert_photos([{"media_key": "mk2", "thumb_url": "old_url"}])
        upsert_photos([{"media_key": "mk2", "thumb_url": "new_url"}])

        photo = get_photo("mk2")
        assert photo["thumb_url"] == "new_url"

    def test_bulk_insert(self):
        photos = [{"media_key": f"bulk_{i}"} for i in range(100)]
        count = upsert_photos(photos)
        assert count == 100

        stats = get_stats()
        assert stats["total"] >= 100


class TestUpdateScores:
    def test_update_classification(self):
        upsert_photos([{"media_key": "score1"}])
        update_scores("score1", {
            "classification": "delete",
            "blur_score": 12.5,
            "tier_reached": 1,
        })

        photo = get_photo("score1")
        assert photo["classification"] == "delete"
        assert photo["blur_score"] == 12.5
        assert photo["tier_reached"] == 1

    def test_ignores_unknown_columns(self):
        upsert_photos([{"media_key": "score2"}])
        # 'bogus_field' should be silently ignored
        update_scores("score2", {"classification": "keep", "bogus_field": 999})
        photo = get_photo("score2")
        assert photo["classification"] == "keep"

    def test_empty_scores_noop(self):
        upsert_photos([{"media_key": "score3"}])
        update_scores("score3", {})  # should not raise


class TestSetUserOverride:
    def test_override_to_keep(self):
        upsert_photos([{"media_key": "ov1"}])
        update_scores("ov1", {"classification": "delete"})
        set_user_override("ov1", "keep")

        photo = get_photo("ov1")
        assert photo["user_override"] == "keep"
        assert photo["classification"] == "delete"  # original unchanged

    def test_override_to_delete(self):
        upsert_photos([{"media_key": "ov2"}])
        update_scores("ov2", {"classification": "keep"})
        set_user_override("ov2", "delete")

        photo = get_photo("ov2")
        assert photo["user_override"] == "delete"


class TestGetStats:
    def test_empty_db(self):
        stats = get_stats()
        assert stats["total"] == 0
        assert stats["classified"] == 0

    def test_counts_by_classification(self):
        upsert_photos([{"media_key": f"s{i}"} for i in range(6)])
        update_scores("s0", {"classification": "keep"})
        update_scores("s1", {"classification": "keep"})
        update_scores("s2", {"classification": "delete"})
        update_scores("s3", {"classification": "maybe"})
        update_scores("s4", {"classification": "duplicate"})
        # s5 has no classification

        stats = get_stats()
        assert stats["total"] == 6
        assert stats["classified"] == 5
        assert stats["keep"] == 2
        assert stats["delete"] == 1
        assert stats["maybe"] == 1
        assert stats["duplicate"] == 1


class TestGetPhotos:
    def _seed(self):
        upsert_photos([{"media_key": f"gp{i}"} for i in range(5)])
        update_scores("gp0", {"classification": "delete", "combined_score": 0.1})
        update_scores("gp1", {"classification": "keep", "combined_score": 0.9})
        update_scores("gp2", {"classification": "maybe", "combined_score": 0.5})
        update_scores("gp3", {"classification": "delete", "combined_score": 0.2})
        update_scores("gp4", {"classification": "keep", "combined_score": 0.85})

    def test_filter_by_classification(self):
        self._seed()
        deletes = get_photos(classification="delete")
        assert len(deletes) == 2
        assert all(p["classification"] == "delete" for p in deletes)

    def test_pagination(self):
        self._seed()
        page1 = get_photos(limit=2, offset=0)
        page2 = get_photos(limit=2, offset=2)
        assert len(page1) == 2
        assert len(page2) == 2
        assert page1[0]["media_key"] != page2[0]["media_key"]

    def test_sort_by_combined_score(self):
        self._seed()
        photos = get_photos(sort_by="combined_score", sort_dir="asc")
        scores = [p["combined_score"] for p in photos if p["combined_score"] is not None]
        assert scores == sorted(scores)

    def test_invalid_sort_column_defaults(self):
        self._seed()
        # Should not raise even with a bogus sort column
        photos = get_photos(sort_by="DROP TABLE photos; --")
        assert isinstance(photos, list)


class TestGetDuplicateGroups:
    def test_returns_groups(self):
        upsert_photos([{"media_key": "d1"}, {"media_key": "d2"}, {"media_key": "d3"}])
        update_scores("d1", {"duplicate_group_id": "grp_a", "classification": "duplicate"})
        update_scores("d2", {"duplicate_group_id": "grp_a", "classification": "keep", "is_best_in_group": True})
        update_scores("d3", {"duplicate_group_id": "grp_a", "classification": "duplicate"})

        groups = get_duplicate_groups()
        assert len(groups) == 1
        assert groups[0]["count"] == 3
        assert len(groups[0]["members"]) == 3

    def test_no_duplicates_returns_empty(self):
        upsert_photos([{"media_key": "solo"}])
        assert get_duplicate_groups() == []
