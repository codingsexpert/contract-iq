"""LangGraph stateful workflow for ContractIQ with bounded retry & HITL interrupt.

Flow:
    parse_docs
        -> extract_terms (Flash/Pro + deterministic quote-to-bbox grounding)
        -> validate_deterministic (pure Python math, date, conflict, precedence)
        -> [conditional]:
              - if math/date error and retry_count < 1 -> re_extract_pro -> validate_deterministic
              - else -> human_review (LangGraph interrupt)
        -> generate_billing_config
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Optional, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.extractor.gemini_extractor import GeminiContractExtractor
from app.parser.pdf_parser import parse_pdf_bytes
from app.schemas.contract import ExtractedContractTerms, ParsedDocument
from app.schemas.validation import BillingConfig, ValidationReport
from app.validators.engine import generate_billing_config, validate_and_reconcile_deal


class ContractIQState(TypedDict, total=False):
    deal_id: str
    raw_files: list[tuple[str, bytes]]
    parsed_docs: list[ParsedDocument]
    extracted_docs: list[ExtractedContractTerms]
    validation: ValidationReport
    retry_count: int
    models_used: list[str]
    human_decision: dict[str, Any]
    billing_config: BillingConfig
    status: str


ExtractorFn = Callable[
    [ParsedDocument, Optional[bytes], bool, Optional[str]],
    tuple[ExtractedContractTerms, str],
]


def build_contract_workflow(
    extractor_fn: Optional[ExtractorFn] = None,
    checkpointer=None,
):
    """Compile the ContractIQ LangGraph workflow.

    Accepts an injectable `extractor_fn` for fast deterministic unit tests without
    spending API credits.
    """
    if extractor_fn is None:
        gemini = GeminiContractExtractor()

        def _default_extract(parsed_doc, pdf_bytes, force_pro, feedback):
            return gemini.extract_document(
                parsed_doc=parsed_doc,
                pdf_bytes=pdf_bytes,
                force_pro=force_pro,
                validation_feedback=feedback,
            )

        extract_impl: ExtractorFn = _default_extract
    else:
        extract_impl = extractor_fn

    def parse_docs(state: ContractIQState) -> dict[str, Any]:
        raw_files = state.get("raw_files", [])
        if len(raw_files) <= 1:
            parsed_docs = [parse_pdf_bytes(pdf_bytes=b, filename=fn) for fn, b in raw_files]
        else:
            with ThreadPoolExecutor(max_workers=min(4, len(raw_files))) as pool:
                parsed_docs = list(pool.map(lambda item: parse_pdf_bytes(pdf_bytes=item[1], filename=item[0]), raw_files))
        return {"parsed_docs": parsed_docs, "retry_count": 0, "models_used": []}

    def _run_parallel_extraction(
        docs: list[ParsedDocument],
        raw_lookup: dict[str, bytes],
        force_pro: bool,
        feedback: Optional[str],
    ) -> tuple[list[ExtractedContractTerms], list[str]]:
        if len(docs) <= 1:
            results = [
                extract_impl(doc, raw_lookup.get(doc.filename), force_pro, feedback)
                for doc in docs
            ]
        else:
            with ThreadPoolExecutor(max_workers=min(4, len(docs))) as pool:
                results = list(
                    pool.map(
                        lambda doc: extract_impl(doc, raw_lookup.get(doc.filename), force_pro, feedback),
                        docs,
                    )
                )
        extracted = [r[0] for r in results]
        models = [r[1] for r in results]
        return extracted, models

    def extract_terms(state: ContractIQState) -> dict[str, Any]:
        raw_lookup = dict(state.get("raw_files", []))
        models: list[str] = list(state.get("models_used", []))
        extracted, new_models = _run_parallel_extraction(
            state["parsed_docs"], raw_lookup, False, None
        )
        for model_name in new_models:
            if model_name not in models:
                models.append(model_name)
        return {"extracted_docs": extracted, "models_used": models}

    def validate_deterministic(state: ContractIQState) -> dict[str, Any]:
        report = validate_and_reconcile_deal(
            deal_id=state["deal_id"],
            documents=state["extracted_docs"],
        )
        return {"validation": report}

    def route_after_validation(state: ContractIQState) -> str:
        report = state["validation"]
        if report.should_retry_extraction and state.get("retry_count", 0) < 1:
            return "re_extract_pro"
        return "human_review"

    def re_extract_pro(state: ContractIQState) -> dict[str, Any]:
        raw_lookup = dict(state.get("raw_files", []))
        feedback = "\n".join(i.message for i in state["validation"].issues)
        models: list[str] = list(state.get("models_used", []))
        extracted, new_models = _run_parallel_extraction(
            state["parsed_docs"], raw_lookup, True, feedback
        )
        for model_name in new_models:
            if model_name not in models:
                models.append(model_name)
        return {
            "extracted_docs": extracted,
            "models_used": models,
            "retry_count": state.get("retry_count", 0) + 1,
        }

    def human_review(state: ContractIQState) -> dict[str, Any]:
        report = state["validation"]
        decision = interrupt(
            {
                "deal_id": state["deal_id"],
                "requires_human_review": report.requires_human_review,
                "risk_score": report.risk_score,
                "issues": [i.model_dump(mode="json") for i in report.issues],
                "conflicts": [c.model_dump(mode="json") for c in report.conflicts],
                "resolved_terms": report.resolved_terms,
            }
        )
        return {"human_decision": decision or {}, "status": "REVIEWED"}

    def generate_config(state: ContractIQState) -> dict[str, Any]:
        decision = state.get("human_decision", {})
        action = decision.get("action", "APPROVE").upper()
        if action == "REJECT":
            return {"status": "REJECTED"}

        config = generate_billing_config(
            deal_id=state["deal_id"],
            documents=state["extracted_docs"],
            validation=state["validation"],
            human_overrides=decision.get("overrides"),
            approved_by=decision.get("approved_by", "human-reviewer"),
        )
        return {"billing_config": config, "status": "APPROVED"}

    graph = StateGraph(ContractIQState)
    graph.add_node("parse_docs", parse_docs)
    graph.add_node("extract_terms", extract_terms)
    graph.add_node("validate_deterministic", validate_deterministic)
    graph.add_node("re_extract_pro", re_extract_pro)
    graph.add_node("human_review", human_review)
    graph.add_node("generate_config", generate_config)

    graph.add_edge(START, "parse_docs")
    graph.add_edge("parse_docs", "extract_terms")
    graph.add_edge("extract_terms", "validate_deterministic")
    graph.add_conditional_edges(
        "validate_deterministic",
        route_after_validation,
        {
            "re_extract_pro": "re_extract_pro",
            "human_review": "human_review",
        },
    )
    graph.add_edge("re_extract_pro", "validate_deterministic")
    graph.add_edge("human_review", "generate_config")
    graph.add_edge("generate_config", END)

    return graph.compile(checkpointer=checkpointer or MemorySaver())
