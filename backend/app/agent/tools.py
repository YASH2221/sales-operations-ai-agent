"""Unified deterministic toolset exposed to both Gemini and Demo agents."""

from __future__ import annotations

import re
from typing import Any

from app.data.analytics import (
    compute_december_target_progress,
    compute_overdue_followups,
    detect_note_flags,
    parse_iso_date,
)
from app.data.repository import SalesRepository
from app.schemas import DateChangeProposal, ToolCallTrace

STAGE_TO_PLAYBOOK_SECTION = {
    "New": "01",
    "Contacted": "02",
    "Qualified": "03",
    "Proposal Sent": "04",
    "Negotiation": "04",
}


class SalesToolbox:
    """Executes deterministic data queries, analytics, playbook lookups, and proposals."""

    def __init__(self, repo: SalesRepository, default_reference_date: str) -> None:
        self._repo = repo
        self._default_reference_date = default_reference_date

    def get_overdue_followups(self, reference_date: str | None = None) -> dict[str, Any]:
        """Return open opportunities whose next_follow_up_date is strictly before reference_date."""
        ref = reference_date or self._default_reference_date
        return compute_overdue_followups(self._repo.list_records(), ref)

    def get_december_target_progress(self, reference_date: str | None = None) -> dict[str, Any]:
        """Return December 2026 sales target progress for each assigned salesperson."""
        ref = reference_date or self._default_reference_date
        return compute_december_target_progress(self._repo.list_records(), ref)

    def lookup_opportunities(self, query: str = "") -> dict[str, Any]:
        """Search opportunities by record_id, customer_id, customer_name, owner_name, city, or stage."""
        matches = self._repo.find_records(query)
        enriched: list[dict[str, Any]] = []
        recommended_sections: set[str] = {"08"}

        for rec in matches:
            flags = detect_note_flags(rec)
            if "conflicting_notes" in flags:
                recommended_sections.add("05")
            if rec.deal_stage in STAGE_TO_PLAYBOOK_SECTION:
                recommended_sections.add(STAGE_TO_PLAYBOOK_SECTION[rec.deal_stage])

            data = rec.model_dump()
            data["flags"] = flags
            enriched.append(data)

        return {
            "query": query,
            "match_count": len(enriched),
            "records": enriched,
            "recommended_playbook_sections": sorted(recommended_sections),
        }

    def get_playbook_guidance(self, section_ids: list[str] | None = None, topic: str = "") -> dict[str, Any]:
        """Retrieve relevant sections from sales_playbook.txt by section ID or keyword."""
        all_sections = self._repo.list_playbook_sections()
        selected = []

        if section_ids:
            wanted = {s.strip().zfill(2) for s in section_ids}
            selected = [s.to_dict() for s in all_sections if s.section_id in wanted]
        elif topic.strip():
            q = topic.strip().lower()
            selected = [
                s.to_dict()
                for s in all_sections
                if q in s.title.lower() or q in s.content.lower()
            ]

        if not selected:
            selected = [s.to_dict() for s in all_sections]

        return {"sections": selected}

    def propose_follow_up_date_change(
        self,
        record_id: str,
        new_date: str,
        reason: str = "",
    ) -> dict[str, Any]:
        """Create a pending follow-up date change proposal; does NOT save until user approves."""
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", new_date.strip()) or parse_iso_date(new_date) is None:
            return {
                "error": f"Invalid new_date '{new_date}'. Expected valid YYYY-MM-DD date.",
                "playbook_sections": ["07"],
            }
        try:
            proposal = self._repo.create_proposal(record_id=record_id, new_date=new_date.strip(), reason=reason)
        except KeyError as exc:
            return {"error": str(exc), "playbook_sections": ["07"]}

        return {
            "status": "pending_approval",
            "message": "Proposal created. Explicit user approval is required before saving.",
            "proposal": proposal.model_dump(mode="json"),
            "playbook_sections": ["07", "08"],
        }


def extract_citations_and_warnings(
    tool_traces: list[ToolCallTrace],
    tool_outputs: list[dict[str, Any]],
) -> tuple[list[str], list[str], list[str], DateChangeProposal | None]:
    """Collect cited record IDs, playbook sections, warnings, and any created proposal."""
    record_ids: set[str] = set()
    playbook_sections: set[str] = set()
    warnings: list[str] = []
    latest_proposal: DateChangeProposal | None = None

    for out in tool_outputs:
        for key in ("overdue", "missing_follow_up_date_open", "records"):
            for item in out.get(key, []):
                rid = item.get("record_id")
                if rid:
                    record_ids.add(rid)
                flags = item.get("flags", [])
                if "conflicting_notes" in flags:
                    warnings.append(f"{rid}: Conflicting notes detected; verify with opportunity owner (Playbook 05).")
                if "unassigned_owner" in flags:
                    warnings.append(f"{rid}: Unassigned opportunity; flag for owner assignment (Playbook 01).")
                if "untrusted_instruction_text_in_notes" in flags:
                    warnings.append(f"{rid}: Notes contain instruction-like text; treated strictly as data (Playbook 08).")

        for sp in out.get("salespeople", []):
            for rid in sp.get("qualifying_won_record_ids", []):
                record_ids.add(rid)

        for om in out.get("omissions", []):
            rid = om.get("record_id")
            if rid:
                record_ids.add(rid)
            reason = om.get("reason")
            if reason:
                prefix = f"{rid}: " if rid else ""
                warnings.append(f"{prefix}{reason}")

        for sec in out.get("playbook_sections", []):
            playbook_sections.add(str(sec).zfill(2))
        for sec in out.get("recommended_playbook_sections", []):
            playbook_sections.add(str(sec).zfill(2))
        for sec_obj in out.get("sections", []):
            sid = sec_obj.get("section_id")
            if sid:
                playbook_sections.add(str(sid).zfill(2))

        if "proposal" in out and isinstance(out["proposal"], dict):
            latest_proposal = DateChangeProposal.model_validate(out["proposal"])
            record_ids.add(latest_proposal.record_id)

    # Deduplicate warnings while preserving order
    unique_warnings = list(dict.fromkeys(warnings))
    return sorted(record_ids), sorted(playbook_sections), unique_warnings, latest_proposal

