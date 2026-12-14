"""Google Gemini agent implementation using google-genai native function calling."""

from __future__ import annotations

import json
import logging
from typing import Any

from google import genai
from google.genai import types

from app.agent.prompts import SYSTEM_PROMPT, build_user_prompt
from app.agent.tools import SalesToolbox, extract_citations_and_warnings
from app.config import Settings
from app.schemas import ChatMessage, QueryResponse, ToolCallTrace

logger = logging.getLogger(__name__)


class GeminiSalesAgent:
    """Agent powered by Google Gemini with deterministic tool execution."""

    def __init__(self, settings: Settings, toolbox: SalesToolbox) -> None:
        self._settings = settings
        self._toolbox = toolbox

    def _build_tool_declarations(self) -> list[types.Tool]:
        """Declare the deterministic tools exposed to Gemini."""
        declarations = [
            types.FunctionDeclaration(
                name="get_overdue_followups",
                description=(
                    "Retrieve open opportunities whose next_follow_up_date is strictly before "
                    "the reference date, plus open opportunities with missing follow-up dates."
                ),
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "reference_date": types.Schema(
                            type=types.Type.STRING,
                            description="Reference date in YYYY-MM-DD format.",
                        ),
                    },
                ),
            ),
            types.FunctionDeclaration(
                name="get_december_target_progress",
                description=(
                    "Calculate December 2026 target progress for each assigned salesperson "
                    "using Won deals with last_interaction_date in Dec 2026 up to reference_date."
                ),
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "reference_date": types.Schema(
                            type=types.Type.STRING,
                            description="Reference date in YYYY-MM-DD format.",
                        ),
                    },
                ),
            ),
            types.FunctionDeclaration(
                name="lookup_opportunities",
                description=(
                    "Search sales opportunities by record_id (e.g. D-1011), customer_id, "
                    "customer_name, owner_name, city, or deal_stage. Pass empty string for all."
                ),
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "query": types.Schema(
                            type=types.Type.STRING,
                            description="Search term such as D-1011 or customer name.",
                        ),
                    },
                ),
            ),
            types.FunctionDeclaration(
                name="get_playbook_guidance",
                description="Retrieve guidance sections from sales_playbook.txt by section IDs or topic.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "section_ids": types.Schema(
                            type=types.Type.ARRAY,
                            items=types.Schema(type=types.Type.STRING),
                            description="List of 2-digit section IDs like ['02', '05'].",
                        ),
                        "topic": types.Schema(
                            type=types.Type.STRING,
                            description="Optional keyword topic if section IDs are unknown.",
                        ),
                    },
                ),
            ),
            types.FunctionDeclaration(
                name="propose_follow_up_date_change",
                description=(
                    "Propose a follow-up date change for an opportunity record. Does NOT save "
                    "until the user explicitly approves."
                ),
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "record_id": types.Schema(
                            type=types.Type.STRING,
                            description="Opportunity record_id, e.g. D-1002.",
                        ),
                        "new_date": types.Schema(
                            type=types.Type.STRING,
                            description="Proposed next_follow_up_date in YYYY-MM-DD format.",
                        ),
                        "reason": types.Schema(
                            type=types.Type.STRING,
                            description="Brief reason for the proposed date change.",
                        ),
                    },
                    required=["record_id", "new_date"],
                ),
            ),
        ]
        return [types.Tool(function_declarations=declarations)]

    def _dispatch_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        """Execute a named tool on SalesToolbox safely."""
        if name == "get_overdue_followups":
            return self._toolbox.get_overdue_followups(reference_date=args.get("reference_date"))
        if name == "get_december_target_progress":
            return self._toolbox.get_december_target_progress(reference_date=args.get("reference_date"))
        if name == "lookup_opportunities":
            return self._toolbox.lookup_opportunities(query=args.get("query", ""))
        if name == "get_playbook_guidance":
            return self._toolbox.get_playbook_guidance(
                section_ids=args.get("section_ids"),
                topic=args.get("topic", ""),
            )
        if name == "propose_follow_up_date_change":
            return self._toolbox.propose_follow_up_date_change(
                record_id=args.get("record_id", ""),
                new_date=args.get("new_date", ""),
                reason=args.get("reason", ""),
            )
        return {"error": f"Unknown tool '{name}'."}

    def run(
        self,
        question: str,
        reference_date: str,
        history: list[ChatMessage] | None = None,
    ) -> QueryResponse:
        """Run the Gemini tool-calling loop and return a grounded QueryResponse."""
        if not self._settings.has_valid_gemini_key:
            raise RuntimeError("GEMINI_API_KEY is not configured.")

        client = genai.Client(api_key=self._settings.gemini_api_key)
        tools = self._build_tool_declarations()
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=tools,
            temperature=0.1,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )

        contents: list[types.Content] = []
        for msg in (history or [])[-10:]:
            gemini_role = "model" if msg.role == "assistant" else "user"
            contents.append(
                types.Content(
                    role=gemini_role,
                    parts=[types.Part.from_text(text=msg.content)],
                )
            )
        contents.append(
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=build_user_prompt(question, reference_date))],
            )
        )

        tool_traces: list[ToolCallTrace] = []
        tool_outputs: list[dict[str, Any]] = []
        final_text = ""

        for _ in range(self._settings.max_tool_turns):
            response = client.models.generate_content(
                model=self._settings.gemini_model,
                contents=contents,
                config=config,
            )

            candidate = response.candidates[0] if response.candidates else None
            if candidate and candidate.content:
                contents.append(candidate.content)

            function_calls = response.function_calls or []
            if not function_calls:
                final_text = response.text or ""
                break

            response_parts: list[types.Part] = []
            for fc in function_calls:
                args = dict(fc.args) if fc.args else {}
                result = self._dispatch_tool(fc.name, args)
                tool_outputs.append(result)
                tool_traces.append(
                    ToolCallTrace(
                        tool_name=fc.name,
                        arguments=args,
                        summary=f"Executed {fc.name}",
                    )
                )
                response_parts.append(
                    types.Part.from_function_response(
                        name=fc.name,
                        response={"result": json.loads(json.dumps(result, default=str))},
                    )
                )

            contents.append(types.Content(role="user", parts=response_parts))

        if not final_text:
            final_text = (
                "Unable to complete a natural-language summary within the tool-turn limit. "
                "Please review the cited records and warnings."
            )

        record_ids, playbook_sections, warnings, proposal = extract_citations_and_warnings(
            tool_traces, tool_outputs
        )

        return QueryResponse(
            answer=final_text.strip(),
            mode="gemini",
            model_name=self._settings.gemini_model,
            simulated=False,
            reference_date=reference_date,
            cited_record_ids=record_ids,
            cited_playbook_sections=playbook_sections,
            warnings=warnings,
            tool_calls=tool_traces,
            proposal=proposal,
        )

