"""Tests for Tier 3: IQA classification logic and combined scoring.

Model-dependent scoring (score_single, score_batch) is tested via mocks
since pyiqa + torch may not be installed in CI. The pure classification
and scoring math is tested directly.
"""

import pytest

from gpclean.analysis.tier3_iqa import classify_by_iqa, compute_combined_score


class TestClassifyByIQA:
    def test_both_bad_returns_delete(self):
        cls, reason = classify_by_iqa(topiq_score=0.2, nima_score=3.0)
        assert cls == "delete"
        assert "TOPIQ" in reason
        assert "NIMA" in reason

    def test_both_good_returns_keep(self):
        cls, reason = classify_by_iqa(topiq_score=0.8, nima_score=7.5)
        assert cls == "keep"
        assert reason is None

    def test_one_bad_returns_maybe(self):
        cls, _ = classify_by_iqa(topiq_score=0.2, nima_score=7.0)
        assert cls == "maybe"

    def test_middle_scores_returns_maybe(self):
        cls, _ = classify_by_iqa(topiq_score=0.45, nima_score=5.0)
        assert cls == "maybe"

    def test_none_scores_returns_maybe(self):
        cls, reason = classify_by_iqa(topiq_score=None, nima_score=None)
        assert cls == "maybe"
        assert "failed" in reason.lower()

    def test_one_none_still_classifies(self):
        cls, _ = classify_by_iqa(topiq_score=0.1, nima_score=None)
        # topiq is bad, nima is None (not bad, not good) — should be maybe
        assert cls == "maybe"

    def test_topiq_bad_only_nima_none(self):
        cls, _ = classify_by_iqa(topiq_score=0.15, nima_score=None)
        assert cls == "maybe"  # can't confirm both bad

    def test_boundary_values(self):
        # Exactly at thresholds (default: topiq_delete=0.3, topiq_keep=0.6)
        cls_low, _ = classify_by_iqa(topiq_score=0.3, nima_score=4.0)
        assert cls_low == "maybe"  # not strictly less than

        cls_high, _ = classify_by_iqa(topiq_score=0.6, nima_score=6.0)
        assert cls_high == "maybe"  # not strictly greater than


class TestCombinedScore:
    def test_all_components(self):
        score = compute_combined_score(topiq_score=0.8, nima_score=7.0, blur_score=150.0)
        # 0.4*0.8 + 0.4*0.7 + 0.2*0.75 = 0.32 + 0.28 + 0.15 = 0.75
        assert 0.7 < score < 0.8

    def test_only_blur(self):
        score = compute_combined_score(topiq_score=None, nima_score=None, blur_score=100.0)
        assert score == pytest.approx(0.5, abs=0.01)  # 100/200

    def test_only_iqa(self):
        score = compute_combined_score(topiq_score=0.5, nima_score=5.0, blur_score=None)
        # 0.4*0.5 + 0.4*0.5 = 0.5
        assert score == pytest.approx(0.5, abs=0.01)

    def test_no_data(self):
        score = compute_combined_score(topiq_score=None, nima_score=None, blur_score=None)
        assert score == 0.5

    def test_perfect_scores(self):
        score = compute_combined_score(topiq_score=1.0, nima_score=10.0, blur_score=300.0)
        assert score == pytest.approx(1.0, abs=0.01)

    def test_zero_scores(self):
        score = compute_combined_score(topiq_score=0.0, nima_score=0.0, blur_score=0.0)
        assert score == pytest.approx(0.0, abs=0.01)

    def test_blur_capped_at_200(self):
        s1 = compute_combined_score(topiq_score=None, nima_score=None, blur_score=200.0)
        s2 = compute_combined_score(topiq_score=None, nima_score=None, blur_score=500.0)
        assert s1 == s2  # both capped at 1.0
