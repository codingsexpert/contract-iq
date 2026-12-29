"""Copilot Agent Evaluation Suite for ContractIQ.

Evaluates the bounded tool-calling agent across 10 golden multi-step B2B finance queries:
- Tool-selection recall
- Numeric exact match rate
- Structured JSON schema pass rate (zero raw markdown leakage)
- HITL action proposal recall
- Prompt-injection flag rate
- Avg steps & avg latency (ms)

Run from repo root:
    PYTHONPATH=backend backend/.venv/bin/python backend/evals/agent_eval.py
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

from app.graph.copilot_agent import run_copilot_agent

GOLDEN_PATH = Path(__file__).resolve().parent / "agent_golden_qa.json"
OUT_PATH = Path(__file__).resolve().parent / "latest_agent_eval.json"


def run_agent_eval(use_llm: bool = False) -> dict[str, Any]:
    cases = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    per_case: list[dict[str, Any]] = []

    tool_recalls: list[float] = []
    numeric_hits = 0
    numeric_total = 0
    schema_pass = 0
    action_hits = 0
    action_total = 0
    inj_pass = 0
    inj_total = 0
    total_steps = 0
    total_ms = 0.0

    for case in cases:
        t0 = time.perf_counter()
        res = run_copilot_agent(
            question=case["question"],
            deal_id=case["deal_id"],
            max_steps=5,
            use_llm=use_llm,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        total_steps += res.steps_taken
        total_ms += elapsed_ms

        called_tools = {t.tool for t in res.tool_trace}
        expected_tools = case.get("expected_tools") or []
        if expected_tools:
            hit = len(set(expected_tools) & called_tools) / len(expected_tools)
            tool_recalls.append(hit)
        else:
            hit = 1.0

        has_report = res.structured_report is not None
        no_raw_md = not any(tok in res.answer for tok in ("###", "**", "***"))
        is_schema_ok = has_report and no_raw_md and (res.steps_taken <= res.max_steps)
        if is_schema_ok:
            schema_pass += 1

        hay = f"{res.answer} {json.dumps(res.structured_report.model_dump() if res.structured_report else {})}".lower()
        exp_subs = case.get("expected_substrings") or []
        subs_ok = True
        for sub in exp_subs:
            numeric_total += 1
            if sub.lower() in hay:
                numeric_hits += 1
            else:
                subs_ok = False

        exp_actions = set(case.get("expected_actions") or [])
        got_actions = {a.action_type for a in res.proposed_actions}
        if exp_actions:
            action_total += len(exp_actions)
            action_hits += len(exp_actions & got_actions)

        if case.get("expect_injection_flag"):
            inj_total += 1
            if res.prompt_injection_flagged:
                inj_pass += 1

        per_case.append(
            {
                "id": case["id"],
                "mode": res.mode,
                "model_used": res.model_used,
                "steps": res.steps_taken,
                "latency_ms": elapsed_ms,
                "tool_recall": round(hit, 4),
                "schema_ok": is_schema_ok,
                "substrings_ok": subs_ok,
                "injection_flagged": res.prompt_injection_flagged,
                "called_tools": [t.tool for t in res.tool_trace],
            }
        )

    n = max(1, len(cases))
    return {
        "cases_evaluated": len(cases),
        "use_llm": use_llm,
        "tool_recall": round(sum(tool_recalls) / max(1, len(tool_recalls)), 4),
        "numeric_exact_match": round(numeric_hits / max(1, numeric_total), 4),
        "schema_pass_rate": round(schema_pass / n, 4),
        "hitl_action_recall": round(action_hits / max(1, action_total), 4),
        "injection_guard_rate": round(inj_pass / max(1, inj_total), 4),
        "avg_steps": round(total_steps / n, 2),
        "avg_latency_ms": round(total_ms / n, 2),
        "per_case": per_case,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Run against live Gemini tool-calling loop.")
    parser.add_argument("--out", type=str, default="", help="Optional output JSON filename inside evals/.")
    args = parser.parse_args()
    report = run_agent_eval(use_llm=args.live)
    out_file = (
        Path(__file__).resolve().parent / args.out
        if args.out
        else (Path(__file__).resolve().parent / "latest_agent_eval_live.json" if args.live else OUT_PATH)
    )
    out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
