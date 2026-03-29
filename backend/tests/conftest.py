"""Shared fixtures for gpclean tests."""

import io
import os
import tempfile
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image


@pytest.fixture(autouse=True)
def _use_temp_db(monkeypatch, tmp_path):
    """Every test gets its own temporary SQLite database."""
    db_path = tmp_path / "test.db"
    monkeypatch.setattr("gpclean.config.settings.db_path", db_path)
    from gpclean.db import init_db
    init_db(db_path)
    return db_path


# ── Synthetic image generators ──


def _make_jpeg(img_array: np.ndarray, quality: int = 85) -> bytes:
    """Encode a numpy BGR array to JPEG bytes."""
    ok, buf = cv2.imencode(".jpg", img_array, [cv2.IMWRITE_JPEG_QUALITY, quality])
    assert ok
    return buf.tobytes()


@pytest.fixture()
def sharp_photo() -> bytes:
    """A sharp, well-exposed 800x600 photo with plenty of high-frequency detail."""
    img = np.random.randint(40, 220, (600, 800, 3), dtype=np.uint8)
    # Add edges to boost Laplacian variance
    cv2.rectangle(img, (100, 100), (700, 500), (255, 255, 255), 3)
    cv2.putText(img, "SHARP", (250, 350), cv2.FONT_HERSHEY_SIMPLEX, 3, (0, 0, 0), 5)
    for i in range(0, 800, 20):
        cv2.line(img, (i, 0), (i, 600), (200, 200, 200), 1)
    return _make_jpeg(img)


@pytest.fixture()
def blurry_photo() -> bytes:
    """A heavily blurred photo that should fail Tier 1 blur check."""
    img = np.full((600, 800, 3), 128, dtype=np.uint8)
    cv2.putText(img, "X", (300, 400), cv2.FONT_HERSHEY_SIMPLEX, 5, (140, 140, 140), 3)
    img = cv2.GaussianBlur(img, (71, 71), 30)
    return _make_jpeg(img)


@pytest.fixture()
def dark_photo() -> bytes:
    """A nearly black photo that should fail Tier 1 exposure check."""
    img = np.random.randint(0, 10, (600, 800, 3), dtype=np.uint8)
    return _make_jpeg(img)


@pytest.fixture()
def bright_photo() -> bytes:
    """A blown-out photo that should fail Tier 1 exposure check."""
    img = np.random.randint(245, 256, (600, 800, 3), dtype=np.uint8)
    return _make_jpeg(img)


@pytest.fixture()
def tiny_photo() -> bytes:
    """A tiny 50x50 image that should fail Tier 1 resolution check."""
    img = np.random.randint(0, 255, (50, 50, 3), dtype=np.uint8)
    return _make_jpeg(img)


@pytest.fixture()
def duplicate_pair() -> tuple[bytes, bytes]:
    """Two near-identical images (one slightly cropped) for dedup testing."""
    base = np.random.randint(30, 225, (600, 800, 3), dtype=np.uint8)
    cv2.rectangle(base, (200, 150), (600, 450), (0, 128, 255), -1)
    img_a = base.copy()
    # img_b: minor crop — should still match perceptual hash
    img_b = base[5:595, 5:795].copy()
    img_b = cv2.resize(img_b, (800, 600))
    return _make_jpeg(img_a), _make_jpeg(img_b)


@pytest.fixture()
def screenshot_photo() -> bytes:
    """An image matching common iPhone screenshot dimensions with uniform status bar."""
    img = np.random.randint(60, 200, (2532, 1170, 3), dtype=np.uint8)
    # Uniform status bar at top
    img[:126, :] = (40, 40, 40)
    # Uniform nav bar at bottom
    img[-126:, :] = (20, 20, 20)
    # Downscale for faster encoding (Tier 1 uses original dims for resolution check)
    small = cv2.resize(img, (117, 253))
    return _make_jpeg(small)
