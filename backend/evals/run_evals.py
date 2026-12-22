"""Automated evaluation runner for ContractIQ against ground-truth JSON deals.

Computes:
- Field Exact Match accuracy
- Numeric Exact Match accuracy
- Conflict Detection Recall
- Math Error Detection Recall
- Citation Grounding Rate (fraction of extracted fields with matched bbox)

Run from repo root:
    PYTHONPATH=backend backend/.venv/bin/python backend/evals/run_evals.py
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from app.graph.workflow import build_contract_workflow
from app.rag.chat import answer_contract_question

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = REPO_ROOT / "sample_contracts"
GT_DIR = Path(__file__).resolve().parent / "ground_truth"

_NUMERIC_FIELDS = {
    "term_months",
    "payment_terms_days",
    "late_fee_percent",
    "total_contract_value",
    "annual_recurring_revenue",
    "minimum_annual_commitment",
    "renewal_notice_days",
}


def _values_match(expected: Any, actual: Any, is_numeric: bool) -> bool:
    if expected is None and actual is None:
        return True
    if expected is None or actual is None:
        return False
    if is_numeric:
        try:
            return abs(float(expected) - float(actual)) <= 0.01
        except (TypeError, ValueError):
            return False
    if isinstance(expected, str) and isinstance(actual, str):
        return expected.strip().lower() == actual.strip().lower()
    return expected == actual


def run_benchmark() -> dict[str, Any]:
    gt_files = sorted(GT_DIR.glob("*.json"))
    if not gt_files:
        raise RuntimeError(f"No ground-truth files found in {GT_DIR}")

    workflow = build_contract_workflow()

    field_total = 0
    field_correct = 0
    num_total = 0
    num_correct = 0
    expected_conflicts_total = 0
    detected_conflicts_total = 0
    expected_math_total = 0
    detected_math_total = 0
    citations_total = 0
    citations_grounded = 0
    per_deal: list[dict[str, Any]] = []

    for gt_path in gt_files:
        gt = json.loads(gt_path.read_text(encoding="utf-8"))
        deal_id = gt["deal_id"]
        raw_files = [
            (name, (SAMPLE_DIR / name).read_bytes())
            for name in gt["documents"]
        ]

        t0 = time.perf_counter()
        result = workflow.invoke(
            {"deal_id": deal_id, "raw_files": raw_files},
            config={"configurable": {"thread_id": f"eval-{deal_id}"}},
        )
        latency_s = round(time.perf_counter() - t0, 2)

        validation = result["validation"]
        resolved = validation.resolved_terms

        deal_field_hits = 0
        deal_field_count = 0
        for field_name, exp_val in gt["effective_terms"].items():
            is_num = field_name in _NUMERIC_FIELDS
            act_val = resolved.get(field_name)
            matched = _values_match(exp_val, act_val, is_num)
            field_total += 1
            deal_field_count += 1
            if matched:
                field_correct += 1
                deal_field_hits += 1
            if is_num:
                num_total += 1
                if matched:
                    num_correct += 1

        exp_conflict_fields = {c["field"] for c in gt.get("expected_conflicts", [])}
        act_conflict_fields = {c.field_name for c in validation.conflicts}
        expected_conflicts_total += len(exp_conflict_fields)
        detected_conflicts_total += len(exp_conflict_fields & act_conflict_fields)

        exp_math_rules = {m["rule"] for m in gt.get("expected_math_errors", [])}
        act_math_rules = {i.rule for i in validation.issues}
        expected_math_total += len(exp_math_rules)
        detected_math_total += len(exp_math_rules & act_math_rules)

        for doc in result.get("extracted_docs", []):
            for fname in gt["effective_terms"].keys():
                fld = getattr(doc, fname, None)
                if fld is not None and fld.value is not None:
                    citations_total += 1
                    if fld.evidence and fld.evidence.bbox_norm is not None:
                        citations_grounded += 1

        per_deal.append(
            {
                "deal_id": deal_id,
                "field_accuracy": round(deal_field_hits / max(deal_field_count, 1), 3),
                "conflicts_detected": sorted(act_conflict_fields),
                "math_errors_detected": sorted(
                    r for r in act_math_rules if "sum" in r or "qty" in r
                ),
                "retry_count": result.get("retry_count", 0),
                "models_used": result.get("models_used", []),
                "latency_s": latency_s,
            }
        )

    summary = {
        "deals_evaluated": len(gt_files),
        "field_exact_match": round(field_correct / max(field_total, 1), 4),
        "numeric_exact_match": round(num_correct / max(num_total, 1), 4),
        "conflict_recall": (
            round(detected_conflicts_total / expected_conflicts_total, 4)
            if expected_conflicts_total
            else 1.0
        ),
        "math_error_recall": (
            round(detected_math_total / expected_math_total, 4)
            if expected_math_total
            else 1.0
        ),
        "citation_grounding_rate": round(citations_grounded / max(citations_total, 1), 4),
        "per_deal": per_deal,
    }
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run ContractIQ evaluation benchmark.")
    parser.add_argument("--with-judge", action="store_true", help="Run LLM-as-a-Judge quality rubric on RAG QA.")
    parser.add_argument("--regression-gate", action="store_true", help="Fail non-zero if accuracy regresses vs baseline.")
    parser.add_argument("--max-drop", type=float, default=0.03, help="Allowed metric drop before failing gate.")
    args = parser.parse_args()

    from evals.llm_judge import check_regression_gate, evaluate_with_judge

    report = run_benchmark()

    if args.with_judge:
        rag_resp = answer_contract_question(
            "Compare payment terms and auto-renewal notice windows for Acme and Globex.",
            top_k=5,
        )
        ctx = "\n\n".join(
            f"[{h.citation_index}] {h.chunk.content}" for h in rag_resp.citations
        )
        judge = evaluate_with_judge(
            task=rag_resp.question,
            source_context=ctx,
            candidate_output=rag_resp.answer,
        )
        report["llm_judge"] = judge.model_dump()

    if args.regression_gate:
        passed, regressions = check_regression_gate(report, max_drop=args.max_drop)
        report["regression_gate"] = {"passed": passed, "regressions": regressions}
        print(json.dumps(report, indent=2))
        if not passed:
            sys.exit(1)
    else:
        print(json.dumps(report, indent=2))
