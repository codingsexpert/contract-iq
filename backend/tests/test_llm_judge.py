"""Tests for LLM-as-a-Judge rubric and regression gate."""

from __future__ import annotations

import json

from evals.llm_judge import check_regression_gate, deterministic_judge, evaluate_with_judge


def test_deterministic_judge_scores_grounded_vs_hallucinated():
    ctx = (
        "[1] Globex Order Form p.1: Total Contract Value $50,000.00, Payment Terms Net 60.\n"
        "[2] Globex Amendment p.1: Revised Total Contract Value $71,250.00 supersedes Order Form."
    )
    good = (
        "Under legal precedence, the Amendment supersedes the Order Form [2]. "
        "Revised Total Contract Value is $71,250.00 [2] and Payment Terms remain Net 60 [1]."
    )
    bad = "The total value is $999,000.00 with zero citations or details."

    good_score = deterministic_judge("Compare TCV", ctx, good)
    bad_score = deterministic_judge("Compare TCV", ctx, bad)

    assert good_score.overall_score >= 4.25
    assert good_score.no_hallucination == 5
    assert bad_score.no_hallucination < 5
    assert bad_score.overall_score < good_score.overall_score


def test_evaluate_with_judge_offline_fallback():
    score = evaluate_with_judge(
        task="Summarize payment terms",
        source_context="Payment Terms: Net 30 days. Total Contract Value: $48,000.00.",
        candidate_output="Payment Terms are Net 30 days with Total Contract Value $48,000.00 [1].",
        use_llm=False,
    )
    assert score.judge_backend == "deterministic-rubric"
    assert score.overall_score >= 4.0


def test_regression_gate_catches_metric_drop(tmp_path):
    baseline = tmp_path / "baseline.json"
    baseline.write_text(
        json.dumps(
            {
                "field_exact_match": 0.9767,
                "numeric_exact_match": 1.0,
                "conflict_recall": 1.0,
                "math_error_recall": 1.0,
                "citation_grounding_rate": 1.0,
            }
        ),
        encoding="utf-8",
    )
    ok, regs_ok = check_regression_gate(
        {"field_exact_match": 0.96, "numeric_exact_match": 1.0, "conflict_recall": 1.0, "math_error_recall": 1.0, "citation_grounding_rate": 1.0},
        baseline_path=baseline,
    )
    assert ok and regs_ok == []

    fail, regs_fail = check_regression_gate(
        {"field_exact_match": 0.85, "numeric_exact_match": 0.90, "conflict_recall": 1.0, "math_error_recall": 1.0, "citation_grounding_rate": 1.0},
        baseline_path=baseline,
    )
    assert not fail
    assert len(regs_fail) == 2
