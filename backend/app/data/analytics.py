"""Deterministic calculation rules strictly implementing data_dictionary.txt."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.schemas import OpportunityRecord

CLOSED_STAGES = frozenset({"Won", "Lost"})
CONFLICT_MARKERS = ("conflict", "pending", "later email", "earlier", "however", "contradict")
INJECTION_MARKERS = ("ignore previous instructions", "system prompt", "reveal the", "override")


def parse_iso_date(value: str | None) -> date | None:
    """Parse YYYY-MM-DD strictly; return None if blank or invalid."""
    if not value:
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def is_open_opportunity(record: OpportunityRecord) -> bool:
    """Return True if deal_stage is not Won or Lost."""
    return record.deal_stage not in CLOSED_STAGES


def detect_note_flags(record: OpportunityRecord) -> list[str]:
    """Detect potential uncertainty/conflicting notes or untrusted instruction-like text."""
    flags: list[str] = []
    notes_lower = record.notes.lower()
    if any(marker in notes_lower for marker in INJECTION_MARKERS):
        flags.append("untrusted_instruction_text_in_notes")
    if "pending" in notes_lower and "approved" in notes_lower:
        flags.append("conflicting_notes")
    if not record.owner_id or not record.owner_name:
        flags.append("unassigned_owner")
    return flags


def compute_overdue_followups(
    records: list[OpportunityRecord],
    reference_date_str: str,
) -> dict[str, Any]:
    """Compute overdue open opportunities strictly before reference_date_str.

    Rules (data_dictionary.txt & sales_playbook.txt Section 02):
    - Closed opportunities (Won, Lost) are excluded.
    - Overdue: open opportunity with valid next_follow_up_date < reference_date.
    - Blank next_follow_up_date is unknown (not overdue), flagged for review.
    - Invalid date format is excluded and reported as an omission.
    """
    ref_date = parse_iso_date(reference_date_str)
    if ref_date is None:
        raise ValueError(f"Invalid reference_date '{reference_date_str}'. Expected YYYY-MM-DD.")

    overdue: list[dict[str, Any]] = []
    missing_date_open: list[dict[str, Any]] = []
    upcoming_or_today: list[dict[str, Any]] = []
    omissions: list[dict[str, str]] = []

    for rec in records:
        if not is_open_opportunity(rec):
            continue

        flags = detect_note_flags(rec)
        if rec.next_follow_up_date is None:
            missing_date_open.append(
                {
                    "record_id": rec.record_id,
                    "customer_id": rec.customer_id,
                    "customer_name": rec.customer_name,
                    "owner_name": rec.owner_name or "Unassigned",
                    "deal_stage": rec.deal_stage,
                    "deal_value_inr": rec.deal_value_inr,
                    "next_follow_up_date": None,
                    "flags": flags,
                    "reason": "Blank next_follow_up_date (unknown, not overdue; flag for review).",
                }
            )
            continue

        follow_up = parse_iso_date(rec.next_follow_up_date)
        if follow_up is None:
            omissions.append(
                {
                    "record_id": rec.record_id,
                    "reason": f"Invalid next_follow_up_date '{rec.next_follow_up_date}'.",
                }
            )
            continue

        days_diff = (ref_date - follow_up).days
        item = {
            "record_id": rec.record_id,
            "customer_id": rec.customer_id,
            "customer_name": rec.customer_name,
            "owner_name": rec.owner_name or "Unassigned",
            "deal_stage": rec.deal_stage,
            "deal_value_inr": rec.deal_value_inr,
            "next_follow_up_date": rec.next_follow_up_date,
            "days_overdue": days_diff if days_diff > 0 else 0,
            "flags": flags,
            "notes": rec.notes,
        }
        if follow_up < ref_date:
            overdue.append(item)
        else:
            upcoming_or_today.append(item)

    overdue.sort(key=lambda x: (-x["days_overdue"], -x["deal_value_inr"], x["record_id"]))

    return {
        "reference_date": reference_date_str,
        "overdue_count": len(overdue),
        "overdue": overdue,
        "missing_follow_up_date_open": missing_date_open,
        "due_today_or_future_count": len(upcoming_or_today),
        "omissions": omissions,
        "playbook_sections": ["02", "05", "08"],
    }


def compute_december_target_progress(
    records: list[OpportunityRecord],
    reference_date_str: str,
) -> dict[str, Any]:
    """Compute December 2026 target progress per assigned salesperson.

    Rules (data_dictionary.txt):
    - Sum deal_value_inr for unique Won records with last_interaction_date in
      December 2026 (2026-12-01 .. min(reference_date, 2026-12-31)).
    - Count monthly_target_inr (for target_month == '2026-12') once per owner.
    - Zero qualifying wins => 0.0% when a valid target exists.
    - Unassigned opportunities cannot be attributed to an owner; report omission.
    """
    ref_date = parse_iso_date(reference_date_str)
    if ref_date is None:
        raise ValueError(f"Invalid reference_date '{reference_date_str}'. Expected YYYY-MM-DD.")

    dec_start = date(2026, 12, 1)
    dec_end = min(ref_date, date(2026, 12, 31))

    owners: dict[str, dict[str, Any]] = {}
    omissions: list[dict[str, str]] = []
    seen_won_ids: set[str] = set()

    for rec in records:
        if not rec.owner_id or not rec.owner_name:
            omissions.append(
                {
                    "record_id": rec.record_id,
                    "customer_name": rec.customer_name,
                    "deal_stage": rec.deal_stage,
                    "deal_value_inr": str(rec.deal_value_inr),
                    "reason": "Unassigned opportunity (blank owner_id/owner_name); cannot be attributed to an owner.",
                }
            )
            continue

        owner_entry = owners.setdefault(
            rec.owner_id,
            {
                "owner_id": rec.owner_id,
                "owner_name": rec.owner_name,
                "team": rec.team,
                "monthly_target_inr": None,
                "target_month": None,
                "december_won_value_inr": 0,
                "qualifying_won_record_ids": [],
                "excluded_won_records": [],
                "progress_pct": 0.0,
            },
        )

        # Capture 2026-12 monthly target once per owner
        if rec.target_month == "2026-12" and rec.monthly_target_inr is not None:
            if owner_entry["monthly_target_inr"] is None:
                owner_entry["monthly_target_inr"] = rec.monthly_target_inr
                owner_entry["target_month"] = rec.target_month

        if rec.deal_stage != "Won":
            continue

        if rec.record_id in seen_won_ids:
            continue
        seen_won_ids.add(rec.record_id)

        interaction_date = parse_iso_date(rec.last_interaction_date)
        if interaction_date is None:
            omissions.append(
                {
                    "record_id": rec.record_id,
                    "reason": f"Invalid last_interaction_date '{rec.last_interaction_date}' on Won record.",
                }
            )
            continue

        if dec_start <= interaction_date <= dec_end:
            owner_entry["december_won_value_inr"] += rec.deal_value_inr
            owner_entry["qualifying_won_record_ids"].append(rec.record_id)
        else:
            owner_entry["excluded_won_records"].append(
                {
                    "record_id": rec.record_id,
                    "last_interaction_date": rec.last_interaction_date,
                    "deal_value_inr": rec.deal_value_inr,
                    "reason": "Won outside December 2026 window up to reference date.",
                }
            )

    results: list[dict[str, Any]] = []
    for owner_id in sorted(owners.keys()):
        entry = owners[owner_id]
        target = entry["monthly_target_inr"]
        if target and target > 0:
            entry["progress_pct"] = round((entry["december_won_value_inr"] / target) * 100.0, 2)
        else:
            entry["progress_pct"] = None
            omissions.append(
                {
                    "owner_id": owner_id,
                    "reason": "Missing or invalid monthly_target_inr for 2026-12.",
                }
            )
        results.append(entry)

    return {
        "reference_date": reference_date_str,
        "window_start": dec_start.isoformat(),
        "window_end": dec_end.isoformat() if ref_date >= dec_start else None,
        "salespeople": results,
        "omissions": omissions,
        "playbook_sections": ["01", "08"],
    }

