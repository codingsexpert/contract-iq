"""LLM-as-a-Judge evaluator & regression gate for ContractIQ.

Evaluates qualitative dimensions that exact-match metrics miss:
- faithfulness (1-5): claims grounded in source clauses
- reasoning_clarity (1-5): clear explanation of precedence / conflicts
- citation_grounding (1-5): explicit source/page/bracket citations present
- no_hallucination (1-5): no fabricated dollar amounts or unsupported dates

Falls back cleanly to a deterministic rubric verifier during offline CI runs.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.ai.genai_client import get_genai_client
from app.config import get_settings

_MONEY_RE = re.compile(r"\$?\b\d{1,3}(?:,\d{3})+(?:\.\d{2})?\b|\$\d+(?:\.\d{2})?")
_PCT_RE = re.compile(r"\b\d+(?:\.\d+)?%")
_NET_RE = re.compile(r"\bnet\s+(\d{1,3})\b", re.I)
_CITATION_RE = re.compile(r"\[\d+\]|\bp\.?\s*\d+\b|\bpage\s+\d+\b", re.I)

_KEY_METRICS = (
    "field_exact_match",
    "numeric_exact_match",
    "conflict_recall",
    "math_error_recall",
    "citation_grounding_rate",
)


class JudgeScore(BaseModel):
    faithfulness: int = Field(..., ge=1, le=5)
    reasoning_clarity: int = Field(..., ge=1, le=5)
    citation_grounding: int = Field(..., ge=1, le=5)
    no_hallucination: int = Field(..., ge=1, le=5)
    overall_score: float = Field(..., ge=1.0, le=5.0)
    rationale: str
    judge_backend: str


class _RawJudgeOutput(BaseModel):
    faithfulness: int = Field(..., ge=1, le=5)
    reasoning_clarity: int = Field(..., ge=1, le=5)
    citation_grounding: int = Field(..., ge=1, le=5)
    no_hallucination: int = Field(..., ge=1, le=5)
    rationale: str


def _normalize_num(tok: str) -> str:
    return tok.replace("$", "").replace(",", "").rstrip("0").rstrip(".") or "0"


def deterministic_judge(
    task: str,
    source_context: str,
    candidate_output: str,
) -> JudgeScore:
    """Deterministic fallback judge verifying numeric overlap and citation grounding."""
    if not candidate_output.strip():
        return JudgeScore(
            faithfulness=1,
            reasoning_clarity=1,
            citation_grounding=1,
            no_hallucination=1,
            overall_score=1.0,
            rationale="Empty candidate output.",
            judge_backend="deterministic-rubric",
        )

    src_nums = {_normalize_num(m) for m in _MONEY_RE.findall(source_context)}
    out_nums = {_normalize_num(m) for m in _MONEY_RE.findall(candidate_output)}
    unsupported_nums = (out_nums - src_nums) if src_nums else set()

    src_pcts = set(_PCT_RE.findall(source_context))
    out_pcts = set(_PCT_RE.findall(candidate_output))
    unsupported_pcts = (out_pcts - src_pcts) if src_pcts else set()

    src_nets = {m for m in _NET_RE.findall(source_context)}
    out_nets = {m for m in _NET_RE.findall(candidate_output)}
    unsupported_nets = (out_nets - src_nets) if src_nets else set()

    total_unsupported = len(unsupported_nums) + len(unsupported_pcts) + len(unsupported_nets)

    has_citations = len(_CITATION_RE.findall(candidate_output))
    citation_score = 5 if has_citations >= 2 else (4 if has_citations == 1 else 2)
    halluc_score = 5 if total_unsupported == 0 else max(1, 5 - 2 * total_unsupported)

    words_src = set(re.findall(r"[a-z]{4,}", source_context.lower()))
    words_out = set(re.findall(r"[a-z]{4,}", candidate_output.lower()))
    overlap = len(words_src & words_out) / max(min(len(words_out), 25), 1)
    faithfulness = 5 if overlap >= 0.45 and total_unsupported == 0 else (4 if overlap >= 0.25 and total_unsupported == 0 else 2)

    clarity = 5 if 20 <= len(candidate_output.split()) <= 260 else 3
    overall = round((faithfulness + clarity + citation_score + halluc_score) / 4.0, 2)
    rationale = (
        f"Grounding: {total_unsupported} unsupported figure(s) "
        f"(money={len(unsupported_nums)}, pct={len(unsupported_pcts)}, net={len(unsupported_nets)}); "
        f"citations found: {has_citations}; lexical overlap: {overlap:.0%}."
    )
    return JudgeScore(
        faithfulness=faithfulness,
        reasoning_clarity=clarity,
        citation_grounding=citation_score,
        no_hallucination=halluc_score,
        overall_score=overall,
        rationale=rationale,
        judge_backend="deterministic-rubric",
    )


def evaluate_with_judge(
    task: str,
    source_context: str,
    candidate_output: str,
    use_llm: bool = True,
) -> JudgeScore:
    """Run Gemini LLM-as-a-Judge with strict Pydantic rubric, falling back offline."""
    settings = get_settings()
    if use_llm and settings.gemini_api_key:
        prompt = (
            "You are a strict AI evaluation judge for ContractIQ, a financial contract QA platform.\n"
            "Score the CANDIDATE OUTPUT on integers 1..5 for: faithfulness, reasoning_clarity, "
            "citation_grounding, and no_hallucination.\n"
            f"TASK: {task}\n\n"
            f"<source_context>\n{source_context[:5000]}\n</source_context>\n\n"
            f"<candidate_output>\n{candidate_output[:2500]}\n</candidate_output>"
        )
        try:
            from google.genai import types

            client = get_genai_client(api_key=settings.gemini_api_key, timeout_ms=15000)
            for model in ("gemini-3.1-flash-lite", "gemini-3-flash-preview"):
                try:
                    resp = client.models.generate_content(
                        model=model,
                        contents=[prompt],
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json",
                            response_schema=_RawJudgeOutput,
                            temperature=0.0,
                        ),
                    )
                    parsed = _RawJudgeOutput.model_validate(json.loads(resp.text or "{}"))
                    overall = round(
                        (
                            parsed.faithfulness
                            + parsed.reasoning_clarity
                            + parsed.citation_grounding
                            + parsed.no_hallucination
                        )
                        / 4.0,
                        2,
                    )
                    return JudgeScore(
                        faithfulness=parsed.faithfulness,
                        reasoning_clarity=parsed.reasoning_clarity,
                        citation_grounding=parsed.citation_grounding,
                        no_hallucination=parsed.no_hallucination,
                        overall_score=overall,
                        rationale=parsed.rationale,
                        judge_backend=model,
                    )
                except Exception:
                    continue
        except Exception:
            pass

    return deterministic_judge(task, source_context, candidate_output)


def check_regression_gate(
    current: dict[str, Any],
    baseline_path: Optional[Path] = None,
    max_drop: float = 0.03,
) -> tuple[bool, list[str]]:
    """Compare current eval summary against baseline JSON; flag any metric regression."""
    path = baseline_path or (Path(__file__).resolve().parent / "latest_benchmark.json")
    if not path.exists():
        return True, []
    baseline = json.loads(path.read_text(encoding="utf-8"))
    regressions: list[str] = []
    for metric in _KEY_METRICS:
        if metric not in baseline or metric not in current:
            continue
        base_v = float(baseline[metric])
        curr_v = float(current[metric])
        if (base_v - curr_v) > max_drop:
            regressions.append(
                f"{metric} dropped from {base_v:.4f} to {curr_v:.4f} (>{max_drop:.2f} tolerance)"
            )
    return len(regressions) == 0, regressions
