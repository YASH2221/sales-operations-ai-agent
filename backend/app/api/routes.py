"""REST API endpoints for the Sales Operations AI Agent."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.agent.demo_agent import DemoSalesAgent
from app.agent.gemini_agent import GeminiSalesAgent
from app.agent.tools import SalesToolbox
from app.config import Settings
from app.data.analytics import parse_iso_date
from app.data.repository import SalesRepository
from app.schemas import (
    DateChangeProposal,
    HealthResponse,
    OpportunityRecord,
    ProposalDecisionRequest,
    ProposalDecisionResponse,
    QueryRequest,
    QueryResponse,
)

router = APIRouter(prefix="/api", tags=["sales-agent"])


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_repo_dep(request: Request) -> SalesRepository:
    return request.app.state.repo


@router.get("/health", response_model=HealthResponse)
def health_check(
    settings: Settings = Depends(get_settings_dep),
    repo: SalesRepository = Depends(get_repo_dep),
) -> HealthResponse:
    """Return service health, resolved agent mode, and record counts."""
    pending_count = sum(1 for p in repo.list_proposals() if p.status == "pending")
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        version=settings.app_version,
        effective_mode=settings.resolved_mode,
        gemini_model=settings.gemini_model,
        default_reference_date=settings.default_reference_date,
        record_count=len(repo.list_records()),
        pending_proposals=pending_count,
    )


@router.get("/records", response_model=list[OpportunityRecord])
def list_records(
    q: str = Query(default="", description="Optional filter by ID, customer, owner, city, or stage."),
    repo: SalesRepository = Depends(get_repo_dep),
) -> list[OpportunityRecord]:
    """List sales opportunity records."""
    return repo.find_records(q)


@router.get("/records/{record_id}", response_model=OpportunityRecord)
def get_record(
    record_id: str,
    repo: SalesRepository = Depends(get_repo_dep),
) -> OpportunityRecord:
    """Retrieve a single opportunity record by record_id."""
    rec = repo.get_record(record_id)
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Record '{record_id}' not found.")
    return rec


@router.get("/playbook")
def list_playbook(repo: SalesRepository = Depends(get_repo_dep)) -> list[dict[str, str]]:
    """Return parsed sections from sales_playbook.txt."""
    return [sec.to_dict() for sec in repo.list_playbook_sections()]


@router.post("/query", response_model=QueryResponse)
def query_agent(
    payload: QueryRequest,
    settings: Settings = Depends(get_settings_dep),
    repo: SalesRepository = Depends(get_repo_dep),
) -> QueryResponse:
    """Ask a sales operations question and receive an evidence-backed response."""
    ref_date = payload.reference_date or settings.default_reference_date
    if parse_iso_date(ref_date) is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid reference_date '{ref_date}'. Expected YYYY-MM-DD.",
        )

    requested_mode = payload.mode or settings.agent_mode
    if requested_mode == "auto":
        effective_mode = "gemini" if settings.has_valid_gemini_key else "demo"
    else:
        effective_mode = requested_mode

    toolbox = SalesToolbox(repo=repo, default_reference_date=settings.default_reference_date)

    if effective_mode == "gemini":
        if not settings.has_valid_gemini_key:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Gemini mode requested, but GEMINI_API_KEY is missing or placeholder.",
            )
        agent = GeminiSalesAgent(settings=settings, toolbox=toolbox)
        return agent.run(question=payload.question, reference_date=ref_date, history=payload.history)

    demo_agent = DemoSalesAgent(toolbox=toolbox)
    return demo_agent.run(question=payload.question, reference_date=ref_date, history=payload.history)


@router.get("/proposals", response_model=list[DateChangeProposal])
def list_proposals(repo: SalesRepository = Depends(get_repo_dep)) -> list[DateChangeProposal]:
    """List all follow-up date change proposals."""
    return repo.list_proposals()


@router.post("/proposals/{proposal_id}/approve", response_model=ProposalDecisionResponse)
def approve_proposal(
    proposal_id: str,
    _: ProposalDecisionRequest | None = None,
    repo: SalesRepository = Depends(get_repo_dep),
) -> ProposalDecisionResponse:
    """Explicitly approve a pending follow-up date change and persist it in memory."""
    try:
        proposal, updated_record = repo.approve_proposal(proposal_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return ProposalDecisionResponse(
        proposal=proposal,
        updated_record=updated_record,
        message=f"Follow-up date for {updated_record.record_id} updated to {updated_record.next_follow_up_date}.",
    )


@router.post("/proposals/{proposal_id}/reject", response_model=ProposalDecisionResponse)
def reject_proposal(
    proposal_id: str,
    _: ProposalDecisionRequest | None = None,
    repo: SalesRepository = Depends(get_repo_dep),
) -> ProposalDecisionResponse:
    """Reject a pending follow-up date change, leaving the record unchanged."""
    try:
        proposal = repo.reject_proposal(proposal_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    current_record = repo.get_record(proposal.record_id)
    return ProposalDecisionResponse(
        proposal=proposal,
        updated_record=current_record,
        message=f"Proposal {proposal.proposal_id} rejected. Record {proposal.record_id} remains unchanged.",
    )


@router.post("/reset")
def reset_data(repo: SalesRepository = Depends(get_repo_dep)) -> dict[str, str]:
    """Reload original CSV and playbook data (clears in-memory edits and proposals)."""
    repo.reload()
    return {"status": "reset", "message": "Repository reloaded from supplied CSV and playbook."}

