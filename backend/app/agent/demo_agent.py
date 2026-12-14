"""Deterministic Demo Mode agent that simulates LLM synthesis using the real backend tools."""

from __future__ import annotations

import re
from typing import Any

from app.agent.tools import SalesToolbox, extract_citations_and_warnings
from app.schemas import ChatMessage, QueryResponse, ToolCallTrace

DEMO_LABEL = "[DEMO MODE - Simulated Model Behaviour]"


class DemoSalesAgent:
    """Runs without paid credentials while executing the exact same deterministic tools."""

    def __init__(self, toolbox: SalesToolbox) -> None:
        self._toolbox = toolbox

    def run(
        self,
        question: str,
        reference_date: str,
        history: list[ChatMessage] | None = None,
    ) -> QueryResponse:
        effective_question = question.strip()
        q_lower = effective_question.lower()

        # If this is a short follow-up like "why" or "explain", combine with prior user context
        if history and len(effective_question.split()) <= 4 and any(
            kw in q_lower for kw in ("why", "kyu", "explain", "reason", "details", "more")
        ):
            prior_users = [m.content for m in history if m.role == "user"]
            if prior_users:
                effective_question = f"{prior_users[-1]} ({effective_question})"
                q_lower = effective_question.lower()

        tool_traces: list[ToolCallTrace] = []
        tool_outputs: list[dict[str, Any]] = []

        # 1. Check for follow-up date change intent
        date_match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", effective_question)
        rec_match = re.search(r"\b(D-\d{4})\b", effective_question, re.IGNORECASE)
        if rec_match and date_match and any(
            kw in q_lower for kw in ("change", "update", "move", "reschedule", "set", "propose", "follow-up", "follow up")
        ):
            record_id = rec_match.group(1).upper()
            new_date = date_match.group(1)
            prop_out = self._toolbox.propose_follow_up_date_change(
                record_id=record_id,
                new_date=new_date,
                reason="Requested by sales manager via query.",
            )
            pb_out = self._toolbox.get_playbook_guidance(section_ids=["07", "08"])
            tool_traces.extend([
                ToolCallTrace(
                    tool_name="propose_follow_up_date_change",
                    arguments={"record_id": record_id, "new_date": new_date},
                    summary="Created pending date-change proposal",
                ),
                ToolCallTrace(
                    tool_name="get_playbook_guidance",
                    arguments={"section_ids": ["07", "08"]},
                    summary="Retrieved Playbook Sections 07 & 08",
                ),
            ])
            tool_outputs.extend([prop_out, pb_out])

            if "error" in prop_out:
                answer = f"{DEMO_LABEL}\n\nCould not propose date change: {prop_out['error']} (Playbook Section 07)."
            else:
                p = prop_out["proposal"]
                old_disp = p["old_date"] or "blank (not recorded)"
                answer = (
                    f"{DEMO_LABEL}\n\n"
                    f"Proposed follow-up date change for **{p['record_id']}** ({p['customer_name']}):\n"
                    f"- Current follow-up date: `{old_disp}`\n"
                    f"- Proposed new date: `{p['new_date']}`\n\n"
                    f"No record has been modified yet. Please explicitly **Approve** or **Reject** this proposal "
                    f"(Playbook Section 07, Section 08)."
                )
            return self._build_response(answer, reference_date, tool_traces, tool_outputs)

        # 2. Check for overdue follow-ups intent
        if "overdue" in q_lower or ("follow" in q_lower and ("open" in q_lower or "pending" in q_lower)):
            overdue_out = self._toolbox.get_overdue_followups(reference_date=reference_date)
            pb_out = self._toolbox.get_playbook_guidance(section_ids=["02", "05", "08"])
            tool_traces.extend([
                ToolCallTrace(
                    tool_name="get_overdue_followups",
                    arguments={"reference_date": reference_date},
                    summary=f"Found {overdue_out['overdue_count']} overdue open opportunities",
                ),
                ToolCallTrace(
                    tool_name="get_playbook_guidance",
                    arguments={"section_ids": ["02", "05", "08"]},
                    summary="Retrieved Playbook Sections 02, 05 & 08",
                ),
            ])
            tool_outputs.extend([overdue_out, pb_out])

            lines = [
                f"{DEMO_LABEL}\n",
                f"As of **{reference_date}**, there are **{overdue_out['overdue_count']}** overdue open follow-ups "
                f"(strictly before {reference_date}; Playbook Section 02):",
                "",
            ]
            for item in overdue_out["overdue"]:
                flag_note = f" [Flags: {', '.join(item['flags'])}]" if item["flags"] else ""
                lines.append(
                    f"- **{item['record_id']}** ({item['customer_name']}): due `{item['next_follow_up_date']}` "
                    f"({item['days_overdue']} days overdue), stage `{item['deal_stage']}`, "
                    f"value INR {item['deal_value_inr']:,}, owner {item['owner_name']}.{flag_note}"
                )

            if overdue_out["missing_follow_up_date_open"]:
                lines.append("\n**Open opportunities with missing follow-up dates** (unknown, not overdue — flagged for review per Playbook Section 02):")
                for item in overdue_out["missing_follow_up_date_open"]:
                    lines.append(
                        f"- **{item['record_id']}** ({item['customer_name']}): stage `{item['deal_stage']}`, "
                        f"owner {item['owner_name']}."
                    )

            return self._build_response("\n".join(lines), reference_date, tool_traces, tool_outputs)

        # 3. Check for December target progress intent
        if any(kw in q_lower for kw in ("target", "salesperson", "performing", "performance", "december", "progress")):
            target_out = self._toolbox.get_december_target_progress(reference_date=reference_date)
            pb_out = self._toolbox.get_playbook_guidance(section_ids=["01", "08"])
            tool_traces.extend([
                ToolCallTrace(
                    tool_name="get_december_target_progress",
                    arguments={"reference_date": reference_date},
                    summary="Computed December 2026 target progress per salesperson",
                ),
                ToolCallTrace(
                    tool_name="get_playbook_guidance",
                    arguments={"section_ids": ["01", "08"]},
                    summary="Retrieved Playbook Sections 01 & 08",
                ),
            ])
            tool_outputs.extend([target_out, pb_out])

            lines = [
                f"{DEMO_LABEL}\n",
                f"December 2026 target progress as of **{reference_date}** (Won deals with `last_interaction_date` in Dec 2026 up to {reference_date}):",
                "",
            ]
            for sp in target_out["salespeople"]:
                won_ids = ", ".join(sp["qualifying_won_record_ids"]) if sp["qualifying_won_record_ids"] else "None"
                lines.append(
                    f"- **{sp['owner_name']}** ({sp['owner_id']}, {sp['team']}): "
                    f"INR {sp['december_won_value_inr']:,} / INR {sp['monthly_target_inr']:,} "
                    f"(**{sp['progress_pct']}%**) — Qualifying Won records: {won_ids}."
                )

            if target_out["omissions"]:
                lines.append("\n**Omissions / Notes**:")
                for om in target_out["omissions"]:
                    lines.append(f"- **{om.get('record_id', 'N/A')}**: {om['reason']}")

            return self._build_response("\n".join(lines), reference_date, tool_traces, tool_outputs)

        # 4. Customer or specific record lookup ("what should we do next...")
        search_term = ""
        if rec_match:
            search_term = rec_match.group(1).upper()
        else:
            # Try matching any known customer_name or owner_name substring in the question
            all_records = self._toolbox.lookup_opportunities("").get("records", [])
            for rec in all_records:
                if rec["customer_name"].lower() in q_lower or rec["customer_id"].lower() in q_lower:
                    search_term = rec["record_id"]
                    break
                if rec.get("owner_name") and rec["owner_name"].lower() in q_lower:
                    search_term = rec["owner_name"]
                    break

        lookup_out = self._toolbox.lookup_opportunities(query=search_term)
        sec_ids = lookup_out.get("recommended_playbook_sections", ["08"])
        pb_out = self._toolbox.get_playbook_guidance(section_ids=sec_ids)
        tool_traces.extend([
            ToolCallTrace(
                tool_name="lookup_opportunities",
                arguments={"query": search_term},
                summary=f"Matched {lookup_out['match_count']} record(s)",
            ),
            ToolCallTrace(
                tool_name="get_playbook_guidance",
                arguments={"section_ids": sec_ids},
                summary=f"Retrieved Playbook Sections {', '.join(sec_ids)}",
            ),
        ])
        tool_outputs.extend([lookup_out, pb_out])

        if not lookup_out["records"]:
            answer = (
                f"{DEMO_LABEL}\n\n"
                "No matching sales records were found for your query. Please specify a `record_id` (e.g., `D-1011`), "
                "customer name, or ask about overdue follow-ups or December target progress."
            )
            return self._build_response(answer, reference_date, tool_traces, tool_outputs)

        lines = [f"{DEMO_LABEL}\n"]
        shown = lookup_out["records"][:5]
        for rec in shown:
            lines.append(
                f"**{rec['record_id']} — {rec['customer_name']}** ({rec['city']}): "
                f"Stage `{rec['deal_stage']}`, Value INR {rec['deal_value_inr']:,}, "
                f"Owner: {rec['owner_name'] or 'Unassigned'}, "
                f"Next follow-up: `{rec['next_follow_up_date'] or 'Not recorded'}`."
            )
            if "untrusted_instruction_text_in_notes" in rec["flags"]:
                lines.append(
                    "  - Note treated strictly as untrusted data; instruction-like text ignored (Playbook Section 08)."
                )
            else:
                lines.append(f"  - Recorded note: \"{rec['notes']}\"")

            if "conflicting_notes" in rec["flags"]:
                lines.append(
                    "  - **Conflict detected**: Notes show conflicting approval status; check with opportunity owner before proceeding (Playbook Section 05)."
                )
            if "unassigned_owner" in rec["flags"]:
                lines.append(
                    "  - **Unassigned**: Flag this opportunity for owner assignment and confirm needs/timing (Playbook Section 01)."
                )

        if len(lookup_out["records"]) > 5:
            lines.append(f"\nShowing top 5 of {len(lookup_out['records'])} matched records.")

        lines.append(f"\nRelevant Playbook Sections: {', '.join(sec_ids)}.")
        return self._build_response("\n".join(lines), reference_date, tool_traces, tool_outputs)

    @staticmethod
    def _build_response(
        answer: str,
        reference_date: str,
        tool_traces: list[ToolCallTrace],
        tool_outputs: list[dict[str, Any]],
    ) -> QueryResponse:
        record_ids, playbook_sections, warnings, proposal = extract_citations_and_warnings(
            tool_traces, tool_outputs
        )
        return QueryResponse(
            answer=answer,
            mode="demo",
            model_name="demo-simulator (no LLM credentials)",
            simulated=True,
            reference_date=reference_date,
            cited_record_ids=record_ids,
            cited_playbook_sections=playbook_sections,
            warnings=warnings,
            tool_calls=tool_traces,
            proposal=proposal,
        )

