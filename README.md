# Sales Operations AI Agent

A full-stack **Sales Operations AI Agent** built with **FastAPI** (Python), **Google Gemini** (`google-genai` native function calling), **Demo Mode** (credential-free deterministic simulation), and **React + Vite**.

---

## 1. Architecture & Design Notes

### Tool Design
- **Deterministic Analytics (`app/data/analytics.py`)**: All filtering, date comparisons, overdue detection, and December 2026 target progress calculations run in pure Python following `data_dictionary.txt`. The LLM never guesses totals or dates.
- **Unified Toolbox (`app/agent/tools.py`)**: Both the Live Gemini agent (`app/agent/gemini_agent.py`) and Demo Mode agent (`app/agent/demo_agent.py`) invoke the exact same five tools:
  1. `get_overdue_followups(reference_date)`
  2. `get_december_target_progress(reference_date)`
  3. `lookup_opportunities(query)`
  4. `get_playbook_guidance(section_ids, topic)`
  5. `propose_follow_up_date_change(record_id, new_date, reason)`

### Evidence, Uncertainty & Prompt Injection Defense
- Every tool response returns exact `record_id` values, calculation omissions (e.g., `D-1006` unassigned), conflict flags (e.g., `D-1011` approved vs. pending), and relevant `sales_playbook.txt` section numbers.
- Untrusted instruction-like text in sales notes (e.g., `D-1017`) is flagged and treated strictly as data per Playbook Section 08 and `app/agent/prompts.py`.

### Approval Flow & Persistence
- Calling `propose_follow_up_date_change` creates a `pending` proposal (`record_id`, `old_date`, `new_date`) **without** modifying the underlying record.
- Only an explicit `POST /api/proposals/{proposal_id}/approve` updates `next_follow_up_date` in memory. Rejecting (`POST /api/proposals/{proposal_id}/reject`) or abandoning a proposal leaves the record unchanged.
- **Restart Behaviour**: Records and proposals are stored in memory (`SalesRepository`), initialized from `sales_records.csv` on startup. Any approved follow-up date changes reset to the original CSV state when the backend restarts (or when `POST /api/reset` is called).

### Known Limitations
- In-memory storage does not persist across server restarts.
- Demo Mode uses keyword/pattern routing to simulate LLM synthesis without credentials; natural-language paraphrasing outside common patterns works best in Live Gemini mode.

---

## 2. Setup & Configuration

### Environment Variables
Copy `.env.example` to `.env`:
```powershell
Copy-Item .env.example .env
```
- **Live Gemini Mode**: Set `GEMINI_API_KEY=<your_google_ai_studio_key>` and `GEMINI_MODEL=gemini-3.5-flash-lite` in `.env` (keep `AGENT_MODE=auto` or `gemini`). Never commit `.env`.
- **Demo Mode (No Credentials Required)**: Leave `GEMINI_API_KEY` blank or set `AGENT_MODE=demo`. Demo responses are clearly labeled `[DEMO MODE - Simulated Model Behaviour]`.

---

## 3. Running Locally

### Backend (FastAPI)
```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r backend\requirements.txt
cd backend
..\.venv\Scripts\uvicorn.exe app.main:app --reload
```
Backend API runs at `http://127.0.0.1:8000` (Swagger UI at `/docs`).

### Frontend (React + Vite)
```powershell
cd frontend
npm install
npm run dev
```
Frontend runs at `http://localhost:5173` and proxies `/api/*` requests to `http://127.0.0.1:8000`.

---

## 4. Automated Checks

Run the focused `pytest` suite covering overdue calculation + blank/today edge cases, December target math + unassigned omission (`D-1006`), conflicting notes (`D-1011`) + prompt injection (`D-1017`), proposal approval/rejection flow, and multi-turn follow-up history:
```powershell
cd backend
..\.venv\Scripts\pytest.exe -v
```

