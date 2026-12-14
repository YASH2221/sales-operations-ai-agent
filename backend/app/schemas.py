"""Pydantic v2 schemas for API requests, responses, evidence, and proposals."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class OpportunityRecord(BaseModel):
    """Single sales opportunity row from sales_records.csv."""

    record_id: str
    customer_id: str
    customer_name: str
    city: str
    owner_id: str | None = None
    owner_name: str | None = None
    team: str | None = None
    deal_stage: str
    deal_value_inr: int
    created_date: str
    last_interaction_date: str
    next_follow_up_date: str | None = None
    monthly_target_inr: int | None = None
    target_month: str | None = None
    notes: str = ""


class ToolCallTrace(BaseModel):
    """Observability trace of a single tool invocation by the agent."""

    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    summary: str = ""


class DateChangeProposal(BaseModel):
    """Pending or resolved follow-up date change requiring explicit approval."""

    proposal_id: str
    record_id: str
    customer_name: str
    old_date: str | None = None
    new_date: str
    reason: str = ""
    status: Literal["pending", "approved", "rejected"] = "pending"
    created_at: datetime
    resolved_at: datetime | None = None


class ChatMessage(BaseModel):
    """Single conversation turn for multi-turn follow-up context."""

    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=4000)


class QueryRequest(BaseModel):
    """User question payload."""

    question: str = Field(..., min_length=1, max_length=2000)
    reference_date: str | None = Field(
        default=None,
        description="Optional YYYY-MM-DD override. Defaults to 2026-12-11.",
        pattern=r"^\d{4}-\d{2}-\d{2}$",
    )
    mode: Literal["auto", "gemini", "demo"] | None = Field(
        default=None,
        description="Optional per-request mode override.",
    )
    history: list[ChatMessage] = Field(
        default_factory=list,
        max_length=20,
        description="Optional prior conversation turns for follow-up context.",
    )


class QueryResponse(BaseModel):
    """Grounded agent response with citations, tool trace, and optional proposal."""

    answer: str
    mode: Literal["gemini", "demo"]
    model_name: str
    simulated: bool
    reference_date: str
    cited_record_ids: list[str] = Field(default_factory=list)
    cited_playbook_sections: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    tool_calls: list[ToolCallTrace] = Field(default_factory=list)
    proposal: DateChangeProposal | None = None


class ProposalDecisionRequest(BaseModel):
    """Optional payload when approving or rejecting a proposal."""

    comment: str | None = None


class ProposalDecisionResponse(BaseModel):
    """Result of approving or rejecting a follow-up date change proposal."""

    proposal: DateChangeProposal
    updated_record: OpportunityRecord | None = None
    message: str


class HealthResponse(BaseModel):
    """Service health and configuration summary."""

    status: str
    app_name: str
    version: str
    effective_mode: Literal["gemini", "demo"]
    gemini_model: str
    default_reference_date: str
    record_count: int
    pending_proposals: int

