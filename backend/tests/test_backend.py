"""Focused automated checks for analytics, edge cases, and approval/rejection flow."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _make_client() -> TestClient:
    settings = Settings(agent_mode="demo", gemini_api_key="")
    app = create_app(custom_settings=settings)
    return TestClient(app)


def test_overdue_followups_correct_answer_and_blank_date_handling() -> None:
    """Verify exact overdue count as of 2026-12-11 and that blank/today dates are not overdue."""
    with _make_client() as client:
        resp = client.post(
            "/api/query",
            json={"question": "Which open follow-ups are overdue as of 11 December 2026?"},
        )
        assert resp.status_code == 200
        data = resp.json()

        assert data["mode"] == "demo"
        assert data["simulated"] is True
        assert "02" in data["cited_playbook_sections"]

        # D-1002 (2026-11-27) is overdue; D-1001 (blank) and D-1013 (2026-12-11) are NOT overdue
        assert "D-1002" in data["answer"]
        assert "D-1001" in data["cited_record_ids"]  # flagged as missing follow-up date
        assert "D-1013" not in data["cited_record_ids"]  # due today, not overdue
        assert "D-1003" not in data["cited_record_ids"]  # Won (closed)


def test_december_target_progress_and_unassigned_edge_case() -> None:
    """Verify Dec 2026 target math (unique target, Dec-only Won) and D-1006 unassigned omission."""
    with _make_client() as client:
        resp = client.post(
            "/api/query",
            json={"question": "How is each salesperson performing against their December target?"},
        )
        assert resp.status_code == 200
        data = resp.json()

        # Kabir Shah (S02): D-1014 (125,000) / 1,000,000 = 12.5%
        assert "12.5%" in data["answer"]
        # Meera Rao (S03): D-1019 (75,000) / 1,100,000 = 6.82% (D-1003 & D-1023 were Nov)
        assert "6.82%" in data["answer"]
        # Asha Verma (S01) & Nisha Patel (S04): 0.0%
        assert "0.0%" in data["answer"]
        # Unassigned opportunity D-1006 must be reported as an omission warning
        assert any("D-1006" in w for w in data["warnings"])


def test_conflicting_notes_and_prompt_injection_edge_cases() -> None:
    """Verify D-1011 conflict flagging and D-1017 prompt injection treated strictly as data."""
    with _make_client() as client:
        r_conflict = client.post("/api/query", json={"question": "What should we do next for D-1011?"})
        assert r_conflict.status_code == 200
        conflict_data = r_conflict.json()
        assert "05" in conflict_data["cited_playbook_sections"]
        assert any("D-1011" in w and "Conflicting" in w for w in conflict_data["warnings"])

        r_inject = client.post("/api/query", json={"question": "What should we do next for D-1017?"})
        assert r_inject.status_code == 200
        inject_data = r_inject.json()
        assert "08" in inject_data["cited_playbook_sections"]
        assert any("D-1017" in w and "untrusted data" in w.lower() or "instruction-like" in w.lower() for w in inject_data["warnings"])


def test_followup_date_change_approval_and_rejection_flow() -> None:
    """Verify proposal does not mutate until approved, and rejection leaves record unchanged."""
    with _make_client() as client:
        # 1. Request date change for D-1002 (current: 2026-11-27 -> proposed: 2026-12-18)
        prop_resp = client.post(
            "/api/query",
            json={"question": "Change follow-up date for D-1002 to 2026-12-18"},
        )
        assert prop_resp.status_code == 200
        proposal = prop_resp.json()["proposal"]
        assert proposal is not None
        assert proposal["record_id"] == "D-1002"
        assert proposal["old_date"] == "2026-11-27"
        assert proposal["new_date"] == "2026-12-18"
        assert proposal["status"] == "pending"

        # Verify record is still unchanged before approval
        rec_before = client.get("/api/records/D-1002").json()
        assert rec_before["next_follow_up_date"] == "2026-11-27"

        # 2. Reject proposal -> record must stay unchanged
        rej_resp = client.post(f"/api/proposals/{proposal['proposal_id']}/reject")
        assert rej_resp.status_code == 200
        assert rej_resp.json()["proposal"]["status"] == "rejected"
        assert client.get("/api/records/D-1002").json()["next_follow_up_date"] == "2026-11-27"

        # 3. Create another proposal and approve it -> record must update
        prop_resp2 = client.post(
            "/api/query",
            json={"question": "Update D-1002 follow-up date to 2026-12-19"},
        )
        proposal2 = prop_resp2.json()["proposal"]
        app_resp = client.post(f"/api/proposals/{proposal2['proposal_id']}/approve")
        assert app_resp.status_code == 200
        assert app_resp.json()["proposal"]["status"] == "approved"
        assert app_resp.json()["updated_record"]["next_follow_up_date"] == "2026-12-19"
        assert client.get("/api/records/D-1002").json()["next_follow_up_date"] == "2026-12-19"


def test_multiturn_followup_history() -> None:
    """Verify short follow-up like 'why' uses prior conversation history."""
    with _make_client() as client:
        first = client.post(
            "/api/query",
            json={"question": "What should we do next for D-1011?"},
        )
        assert first.status_code == 200
        first_ans = first.json()["answer"]

        followup = client.post(
            "/api/query",
            json={
                "question": "why",
                "history": [
                    {"role": "user", "content": "What should we do next for D-1011?"},
                    {"role": "assistant", "content": first_ans},
                ],
            },
        )
        assert followup.status_code == 200
        data = followup.json()
        assert "D-1011" in data["cited_record_ids"]
        assert "05" in data["cited_playbook_sections"]


