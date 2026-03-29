"""Tests for FastAPI API endpoints."""

import json

import pytest
from fastapi.testclient import TestClient

from gpclean.db import update_scores, upsert_photos
from gpclean.server import app


@pytest.fixture()
def client():
    return TestClient(app)


class TestHealthEndpoints:
    def test_basic_health(self, client):
        resp = client.get("/api/health/basic")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"


class TestStatsEndpoint:
    def test_empty_stats(self, client):
        resp = client.get("/api/stats")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 0

    def test_stats_after_insert(self, client):
        upsert_photos([{"media_key": "api_s1"}, {"media_key": "api_s2"}])
        update_scores("api_s1", {"classification": "keep"})
        update_scores("api_s2", {"classification": "delete"})

        resp = client.get("/api/stats")
        data = resp.json()
        assert data["total"] == 2
        assert data["keep"] == 1
        assert data["delete"] == 1


class TestPhotosListEndpoint:
    def test_empty_list(self, client):
        resp = client.get("/api/photos")
        assert resp.status_code == 200
        assert resp.json()["photos"] == []

    def test_filter_by_classification(self, client):
        upsert_photos([{"media_key": f"list_{i}"} for i in range(3)])
        update_scores("list_0", {"classification": "delete", "combined_score": 0.1})
        update_scores("list_1", {"classification": "keep", "combined_score": 0.9})
        update_scores("list_2", {"classification": "delete", "combined_score": 0.2})

        resp = client.get("/api/photos?classification=delete")
        data = resp.json()
        assert len(data["photos"]) == 2

    def test_pagination(self, client):
        upsert_photos([{"media_key": f"page_{i}"} for i in range(10)])
        for i in range(10):
            update_scores(f"page_{i}", {"classification": "maybe", "combined_score": i / 10})

        resp = client.get("/api/photos?limit=3&offset=0")
        assert len(resp.json()["photos"]) == 3

        resp = client.get("/api/photos?limit=3&offset=7")
        assert len(resp.json()["photos"]) == 3


class TestPhotoDetailEndpoint:
    def test_existing_photo(self, client):
        upsert_photos([{"media_key": "detail_1", "res_width": 1920, "res_height": 1080}])
        resp = client.get("/api/photo/detail_1")
        assert resp.status_code == 200
        assert resp.json()["res_width"] == 1920

    def test_missing_photo(self, client):
        resp = client.get("/api/photo/nonexistent")
        assert resp.status_code == 404


class TestOverrideEndpoint:
    def test_override_to_keep(self, client):
        upsert_photos([{"media_key": "ov_api_1"}])
        resp = client.post("/api/photo/ov_api_1/override", json={"classification": "keep"})
        assert resp.status_code == 200
        assert resp.json()["classification"] == "keep"

    def test_override_to_delete(self, client):
        upsert_photos([{"media_key": "ov_api_2"}])
        resp = client.post("/api/photo/ov_api_2/override", json={"classification": "delete"})
        assert resp.status_code == 200

    def test_invalid_override_rejected(self, client):
        upsert_photos([{"media_key": "ov_api_3"}])
        resp = client.post("/api/photo/ov_api_3/override", json={"classification": "maybe"})
        assert resp.status_code == 400


class TestDuplicatesEndpoint:
    def test_empty(self, client):
        resp = client.get("/api/duplicates")
        assert resp.status_code == 200
        assert resp.json()["groups"] == []

    def test_with_groups(self, client):
        upsert_photos([{"media_key": "dup_api_1"}, {"media_key": "dup_api_2"}])
        update_scores("dup_api_1", {"duplicate_group_id": "g1", "classification": "duplicate"})
        update_scores("dup_api_2", {"duplicate_group_id": "g1", "classification": "keep"})

        resp = client.get("/api/duplicates")
        groups = resp.json()["groups"]
        assert len(groups) == 1
        assert groups[0]["count"] == 2


class TestAnalyzeBatchEndpoint:
    def test_metadata_only_batch(self, client):
        resp = client.post("/api/analyze/batch", json={
            "items": [
                {"media_key": "batch_1", "res_width": 800, "res_height": 600},
                {"media_key": "batch_2", "res_width": 400, "res_height": 300},
            ]
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["batch_size"] == 2
        assert len(data["results"]) == 2

    def test_with_thumbnails(self, client, sharp_photo, blurry_photo):
        metadata = [
            {"media_key": "thumb_1", "res_width": 800, "res_height": 600},
            {"media_key": "thumb_2", "res_width": 800, "res_height": 600},
        ]
        resp = client.post(
            "/api/analyze/batch/with-thumbnails",
            data={"metadata": json.dumps(metadata)},
            files=[
                ("thumb_thumb_1", ("thumb_1.jpg", sharp_photo, "image/jpeg")),
                ("thumb_thumb_2", ("thumb_2.jpg", blurry_photo, "image/jpeg")),
            ],
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["batch_size"] == 2
        results = {r["media_key"]: r for r in data["results"]}
        # Blurry photo should have low blur score
        assert results["thumb_2"]["scores"].get("blur_score", 999) < 100


class TestDashboardEndpoints:
    def test_dashboard_renders(self, client):
        resp = client.get("/dashboard")
        assert resp.status_code == 200
        assert "The Lightbox" in resp.text

    def test_dashboard_stats_partial(self, client):
        resp = client.get("/dashboard/partials/stats")
        assert resp.status_code == 200

    def test_dashboard_grid_partial(self, client):
        resp = client.get("/dashboard/partials/grid")
        assert resp.status_code == 200

    def test_dashboard_photo_detail(self, client):
        upsert_photos([{"media_key": "dash_detail"}])
        update_scores("dash_detail", {"classification": "maybe", "blur_score": 75.0})
        resp = client.get("/dashboard/photo/dash_detail")
        assert resp.status_code == 200
