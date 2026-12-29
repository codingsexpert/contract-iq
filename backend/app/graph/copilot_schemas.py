"""Pydantic schemas for the bounded ContractIQ Copilot Agent."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

MAX_AGENT_STEPS = 5

Tone = Literal["neutral", "accent", "success", "warning", "danger"]
AgentStatusLevel = Literal["CRITICAL", "NEEDS_REVIEW", "WARNING", "OK"]
SectionSeverity = Literal["CRITICAL", "WARNING", "OK", "INFO"]


class AgentMetric(BaseModel):
    label: str
    value: str
    tone: Tone = "neutral"
    sublabel: Optional[str] = None


class AgentSection(BaseModel):
    title: str
    category: str = "GENERAL"
    severity: SectionSeverity = "INFO"
    summary: str = ""
    items: list[str] = Field(default_factory=list)
    recommendation: Optional[str] = None


class AgentStructuredReport(BaseModel):
    overall_status: AgentStatusLevel = "OK"
    executive_summary: str
    key_metrics: list[AgentMetric] = Field(default_factory=list)
    sections: list[AgentSection] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)
    note: Optional[str] = None
    grounding_checks: list[str] = Field(default_factory=list)


class AgentToolTrace(BaseModel):
    step: int
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    status: Literal["OK", "ERROR"] = "OK"
    latency_ms: float
    summary: str
    result_preview: str


class AgentCitation(BaseModel):
    index: int
    deal_id: str
    doc: str
    page: int
    score: float
    excerpt: str


class ProposedAction(BaseModel):
    id: str
    label: str
    action_type: Literal["DOWNLOAD_MEMO_PDF", "PREVIEW_STRIPE_SYNC", "OPEN_FINANCE_TAB"]
    deal_id: Optional[str] = None
    description: str
    requires_human_approval: bool = True


class CopilotAgentRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=1000)
    deal_id: Optional[str] = None
    max_steps: int = Field(default=MAX_AGENT_STEPS, ge=1, le=MAX_AGENT_STEPS)
    use_llm: bool = True


class CopilotAgentResponse(BaseModel):
    question: str
    deal_id: Optional[str] = None
    answer: str
    structured_report: Optional[AgentStructuredReport] = None
    mode: Literal["gemini_tool_calling", "deterministic_planner"]
    model_used: str
    steps_taken: int
    max_steps: int
    latency_ms: float
    prompt_injection_flagged: bool = False
    tool_trace: list[AgentToolTrace] = Field(default_factory=list)
    citations: list[AgentCitation] = Field(default_factory=list)
    proposed_actions: list[ProposedAction] = Field(default_factory=list)

