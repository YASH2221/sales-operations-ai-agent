"""Thread-safe in-memory repository for sales records, playbook sections, and date proposals."""

from __future__ import annotations

import csv
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.schemas import DateChangeProposal, OpportunityRecord


def _clean_optional_str(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped if stripped else None


def _clean_optional_int(value: str | None) -> int | None:
    stripped = _clean_optional_str(value)
    if stripped is None:
        return None
    return int(stripped)


class PlaybookSection:
    """Parsed section from sales_playbook.txt."""

    def __init__(self, section_id: str, title: str, content: str) -> None:
        self.section_id = section_id
        self.title = title
        self.content = content

    def to_dict(self) -> dict[str, str]:
        return {
            "section_id": self.section_id,
            "title": self.title,
            "content": self.content,
        }


class SalesRepository:
    """In-memory store initialized from the supplied CSV and playbook files.

    Note: Updates to follow-up dates and proposals are held in memory for the
    process lifetime and reset to the original CSV state on server restart.
    """

    def __init__(self, csv_path: Path, playbook_path: Path) -> None:
        self._lock = threading.RLock()
        self._csv_path = csv_path
        self._playbook_path = playbook_path
        self._records: dict[str, OpportunityRecord] = {}
        self._record_order: list[str] = []
        self._playbook: dict[str, PlaybookSection] = {}
        self._proposals: dict[str, DateChangeProposal] = {}
        self.reload()

    def reload(self) -> None:
        """Load or reset records from CSV and sections from the playbook."""
        with self._lock:
            self._records.clear()
            self._record_order.clear()
            with self._csv_path.open("r", encoding="utf-8", newline="") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    record = OpportunityRecord(
                        record_id=row["record_id"].strip(),
                        customer_id=row["customer_id"].strip(),
                        customer_name=row["customer_name"].strip(),
                        city=row["city"].strip(),
                        owner_id=_clean_optional_str(row.get("owner_id")),
                        owner_name=_clean_optional_str(row.get("owner_name")),
                        team=_clean_optional_str(row.get("team")),
                        deal_stage=row["deal_stage"].strip(),
                        deal_value_inr=int(row["deal_value_inr"].strip()),
                        created_date=row["created_date"].strip(),
                        last_interaction_date=row["last_interaction_date"].strip(),
                        next_follow_up_date=_clean_optional_str(row.get("next_follow_up_date")),
                        monthly_target_inr=_clean_optional_int(row.get("monthly_target_inr")),
                        target_month=_clean_optional_str(row.get("target_month")),
                        notes=(row.get("notes") or "").strip(),
                    )
                    self._records[record.record_id] = record
                    self._record_order.append(record.record_id)

            self._playbook = self._parse_playbook(self._playbook_path)
            self._proposals.clear()

    @staticmethod
    def _parse_playbook(playbook_path: Path) -> dict[str, PlaybookSection]:
        sections: dict[str, PlaybookSection] = {}
        text = playbook_path.read_text(encoding="utf-8")
        pattern = re.compile(r"^(?:##\s*)?(\d{2})\.\s+(.+)$", re.MULTILINE)
        matches = list(pattern.finditer(text))
        for idx, match in enumerate(matches):
            sec_id = match.group(1)
            title = match.group(2).strip()
            start = match.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
            body = text[start:end].strip()
            sections[sec_id] = PlaybookSection(section_id=sec_id, title=title, content=body)

        # Optionally load supplementary Markdown (.md) knowledge files if a knowledge/ folder exists
        knowledge_dir = playbook_path.parent / "knowledge"
        if knowledge_dir.is_dir():
            for md_file in sorted(knowledge_dir.glob("*.md")):
                md_text = md_file.read_text(encoding="utf-8").strip()
                if not md_text:
                    continue
                md_pattern = re.compile(r"^#{1,2}\s+(.+)$", re.MULTILINE)
                md_matches = list(md_pattern.finditer(md_text))
                if not md_matches:
                    key = f"KB-{md_file.stem}"
                    sections[key] = PlaybookSection(section_id=key, title=md_file.stem, content=md_text)
                else:
                    for idx, m in enumerate(md_matches):
                        start = m.end()
                        end = md_matches[idx + 1].start() if idx + 1 < len(md_matches) else len(md_text)
                        key = f"KB-{md_file.stem}-{idx + 1:02d}"
                        sections[key] = PlaybookSection(
                            section_id=key,
                            title=m.group(1).strip(),
                            content=md_text[start:end].strip(),
                        )
        return sections

    def list_records(self) -> list[OpportunityRecord]:
        """Return copies of all opportunity records in original CSV order."""
        with self._lock:
            return [self._records[rid].model_copy() for rid in self._record_order]

    def get_record(self, record_id: str) -> OpportunityRecord | None:
        """Return a copy of a single opportunity record by record_id."""
        with self._lock:
            rec = self._records.get(record_id.strip().upper())
            return rec.model_copy() if rec else None

    def find_records(self, query: str) -> list[OpportunityRecord]:
        """Case-insensitive search by record_id, customer_id, customer_name, or owner_name."""
        q = query.strip().lower()
        if not q:
            return self.list_records()
        with self._lock:
            matches: list[OpportunityRecord] = []
            for rid in self._record_order:
                rec = self._records[rid]
                haystack = " ".join(
                    filter(
                        None,
                        [
                            rec.record_id,
                            rec.customer_id,
                            rec.customer_name,
                            rec.owner_name,
                            rec.owner_id,
                            rec.city,
                            rec.deal_stage,
                        ],
                    )
                ).lower()
                if q in haystack:
                    matches.append(rec.model_copy())
            return matches

    def list_playbook_sections(self) -> list[PlaybookSection]:
        """Return all parsed playbook sections ordered by section_id."""
        with self._lock:
            return [self._playbook[k] for k in sorted(self._playbook.keys())]

    def get_playbook_section(self, section_id: str) -> PlaybookSection | None:
        """Return a specific playbook section (e.g. '01', '02')."""
        normalized = section_id.strip().zfill(2)
        with self._lock:
            return self._playbook.get(normalized)

    def create_proposal(self, record_id: str, new_date: str, reason: str = "") -> DateChangeProposal:
        """Create a pending follow-up date change proposal without mutating the record."""
        with self._lock:
            rec = self._records.get(record_id.strip().upper())
            if rec is None:
                raise KeyError(f"Record '{record_id}' not found.")
            proposal = DateChangeProposal(
                proposal_id=f"PROP-{uuid.uuid4().hex[:8].upper()}",
                record_id=rec.record_id,
                customer_name=rec.customer_name,
                old_date=rec.next_follow_up_date,
                new_date=new_date,
                reason=reason.strip(),
                status="pending",
                created_at=datetime.now(timezone.utc),
            )
            self._proposals[proposal.proposal_id] = proposal
            return proposal.model_copy()

    def list_proposals(self) -> list[DateChangeProposal]:
        """Return all proposals, newest first."""
        with self._lock:
            return sorted(
                (p.model_copy() for p in self._proposals.values()),
                key=lambda p: p.created_at,
                reverse=True,
            )

    def get_proposal(self, proposal_id: str) -> DateChangeProposal | None:
        """Return a proposal by ID."""
        with self._lock:
            p = self._proposals.get(proposal_id.strip().upper())
            return p.model_copy() if p else None

    def approve_proposal(self, proposal_id: str) -> tuple[DateChangeProposal, OpportunityRecord]:
        """Apply a pending proposal to the target record and mark it approved."""
        with self._lock:
            pid = proposal_id.strip().upper()
            proposal = self._proposals.get(pid)
            if proposal is None:
                raise KeyError(f"Proposal '{proposal_id}' not found.")
            if proposal.status != "pending":
                raise ValueError(f"Proposal '{pid}' is already {proposal.status}.")
            rec = self._records.get(proposal.record_id)
            if rec is None:
                raise KeyError(f"Target record '{proposal.record_id}' not found.")

            rec.next_follow_up_date = proposal.new_date
            proposal.status = "approved"
            proposal.resolved_at = datetime.now(timezone.utc)
            return proposal.model_copy(), rec.model_copy()

    def reject_proposal(self, proposal_id: str) -> DateChangeProposal:
        """Reject a pending proposal, leaving the underlying record unchanged."""
        with self._lock:
            pid = proposal_id.strip().upper()
            proposal = self._proposals.get(pid)
            if proposal is None:
                raise KeyError(f"Proposal '{proposal_id}' not found.")
            if proposal.status != "pending":
                raise ValueError(f"Proposal '{pid}' is already {proposal.status}.")

            proposal.status = "rejected"
            proposal.resolved_at = datetime.now(timezone.utc)
            return proposal.model_copy()

