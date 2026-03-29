"""Tests for Tier 1: OpenCV heuristics (blur, exposure, resolution, screenshot)."""

from gpclean.analysis.tier1_opencv import analyze_tier1


class TestBlurDetection:
    def test_sharp_photo_passes(self, sharp_photo):
        result = analyze_tier1(sharp_photo, 800, 600)
        assert result["classification"] != "delete" or "blurry" not in (result["reason"] or "")
        assert result["scores"]["blur_score"] > 50  # well above threshold

    def test_blurry_photo_flagged(self, blurry_photo):
        result = analyze_tier1(blurry_photo, 800, 600)
        assert result["scores"]["blur_score"] < 50
        assert "blurry" in (result["reason"] or "").lower()


class TestExposure:
    def test_dark_photo_flagged(self, dark_photo):
        result = analyze_tier1(dark_photo, 800, 600)
        assert result["classification"] == "delete"
        assert "dark" in (result["reason"] or "").lower()
        assert result["scores"]["exposure_score"] < 30

    def test_bright_photo_flagged(self, bright_photo):
        result = analyze_tier1(bright_photo, 800, 600)
        assert result["classification"] == "delete"
        assert "blown out" in (result["reason"] or "").lower()
        assert result["scores"]["exposure_score"] > 240

    def test_normal_exposure_passes(self, sharp_photo):
        result = analyze_tier1(sharp_photo, 800, 600)
        score = result["scores"]["exposure_score"]
        assert 30 < score < 240


class TestResolution:
    def test_tiny_image_flagged(self, tiny_photo):
        result = analyze_tier1(tiny_photo, 50, 50)
        assert result["classification"] == "delete"
        assert "tiny" in (result["reason"] or "").lower()

    def test_normal_resolution_passes(self, sharp_photo):
        result = analyze_tier1(sharp_photo, 800, 600)
        assert "tiny" not in (result["reason"] or "")


class TestScreenshotDetection:
    def test_screenshot_dims_flagged(self, screenshot_photo):
        result = analyze_tier1(screenshot_photo, 1170, 2532)
        assert "screenshot" in (result["reason"] or "").lower()

    def test_normal_photo_not_screenshot(self, sharp_photo):
        result = analyze_tier1(sharp_photo, 800, 600)
        assert "screenshot" not in (result["reason"] or "")


class TestEdgeCases:
    def test_corrupt_data_does_not_crash(self):
        result = analyze_tier1(b"not a valid image", 100, 100)
        assert result["classification"] == "maybe"
        assert "could not decode" in (result["reason"] or "").lower()

    def test_empty_data_does_not_crash(self):
        result = analyze_tier1(b"", 0, 0)
        assert result["classification"] == "maybe"

    def test_none_dimensions_handled(self, sharp_photo):
        result = analyze_tier1(sharp_photo, None, None)
        assert result["scores"]["blur_score"] > 0
