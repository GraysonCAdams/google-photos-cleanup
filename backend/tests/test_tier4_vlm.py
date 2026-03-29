"""Tests for Tier 4: VLM response parsing and classification logic.

VLM model loading/inference is NOT tested (requires mlx-vlm + model download).
We test the parsing and classification functions directly.
"""

from gpclean.analysis.tier4_vlm import _parse_vlm_response, classify_by_vlm


class TestParseVLMResponse:
    def test_clean_json(self):
        result = _parse_vlm_response('{"score": 8, "reason": "nice sunset photo", "verdict": "keep"}')
        assert result["vlm_score"] == 8
        assert result["vlm_reason"] == "nice sunset photo"
        assert result["vlm_verdict"] == "keep"

    def test_json_with_surrounding_text(self):
        result = _parse_vlm_response('Here is my analysis: {"score": 3, "reason": "blurry mess", "verdict": "delete"} done.')
        assert result["vlm_score"] == 3
        assert result["vlm_verdict"] == "delete"

    def test_json_in_markdown_block(self):
        result = _parse_vlm_response('```json\n{"score": 5, "reason": "average photo", "verdict": "maybe"}\n```')
        assert result["vlm_score"] == 5
        assert result["vlm_verdict"] == "maybe"

    def test_score_clamped_to_range(self):
        result = _parse_vlm_response('{"score": 15, "reason": "amazing", "verdict": "keep"}')
        assert result["vlm_score"] == 10  # clamped

        result = _parse_vlm_response('{"score": -5, "reason": "terrible", "verdict": "delete"}')
        assert result["vlm_score"] == 1  # clamped

    def test_invalid_verdict_ignored(self):
        result = _parse_vlm_response('{"score": 5, "reason": "ok", "verdict": "uncertain"}')
        assert "vlm_verdict" not in result  # 'uncertain' not in allowed set

    def test_no_json_returns_raw_text(self):
        result = _parse_vlm_response("I think this photo is blurry and should be deleted")
        assert "vlm_reason" in result
        assert "blurry" in result["vlm_reason"]

    def test_empty_string(self):
        result = _parse_vlm_response("")
        assert "vlm_reason" in result or result == {"vlm_reason": ""}

    def test_partial_json(self):
        result = _parse_vlm_response('{"score": 7}')
        assert result.get("vlm_score") == 7

    def test_reason_truncated(self):
        long_reason = "x" * 500
        result = _parse_vlm_response(f'{{"score": 5, "reason": "{long_reason}", "verdict": "maybe"}}')
        assert len(result["vlm_reason"]) <= 200


class TestClassifyByVLM:
    def test_verdict_keep(self):
        cls, reason = classify_by_vlm({"vlm_verdict": "keep", "vlm_reason": "great photo"})
        assert cls == "keep"
        assert reason == "great photo"

    def test_verdict_delete(self):
        cls, _ = classify_by_vlm({"vlm_verdict": "delete", "vlm_reason": "blurry"})
        assert cls == "delete"

    def test_verdict_maybe(self):
        cls, _ = classify_by_vlm({"vlm_verdict": "maybe", "vlm_reason": "average"})
        assert cls == "maybe"

    def test_score_fallback_low(self):
        cls, _ = classify_by_vlm({"vlm_score": 2, "vlm_reason": "junk"})
        assert cls == "delete"

    def test_score_fallback_high(self):
        cls, _ = classify_by_vlm({"vlm_score": 9, "vlm_reason": "stunning"})
        assert cls == "keep"

    def test_score_fallback_middle(self):
        cls, _ = classify_by_vlm({"vlm_score": 5, "vlm_reason": "meh"})
        assert cls == "maybe"

    def test_empty_result(self):
        cls, reason = classify_by_vlm({})
        assert cls == "maybe"
        assert "failed" in reason.lower()

    def test_verdict_overrides_score(self):
        cls, _ = classify_by_vlm({"vlm_verdict": "keep", "vlm_score": 2})
        assert cls == "keep"  # verdict wins over score
