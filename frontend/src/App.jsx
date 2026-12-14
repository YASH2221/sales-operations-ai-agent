import React, { useEffect, useState } from "react";
import {
  approveProposal,
  fetchHealth,
  fetchProposals,
  fetchRecords,
  rejectProposal,
  resetData,
  submitQuery,
} from "./api.js";

const EXAMPLE_QUESTIONS = [
  "Which open follow-ups are overdue as of 11 December 2026?",
  "How is each salesperson performing against their December target?",
  "What should we do next for Sunvale Produce (D-1011)?",
  "What should we do next for D-1017?",
  "Change follow-up date for D-1002 to 2026-12-18",
];

export default function App() {
  const [health, setHealth] = useState(null);
  const [question, setQuestion] = useState(EXAMPLE_QUESTIONS[0]);
  const [referenceDate, setReferenceDate] = useState("2026-12-11");
  const [mode, setMode] = useState("auto");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [response, setResponse] = useState(null);
  const [chatHistory, setChatHistory] = useState([]);

  const [proposals, setProposals] = useState([]);
  const [records, setRecords] = useState([]);
  const [recordFilter, setRecordFilter] = useState("");
  const [highlightedId, setHighlightedId] = useState("");
  const [actionMsg, setActionMsg] = useState("");

  async function loadInitialState(filterText = recordFilter) {
    try {
      const [h, p, r] = await Promise.all([
        fetchHealth(),
        fetchProposals(),
        fetchRecords(filterText),
      ]);
      setHealth(h);
      setProposals(p);
      setRecords(r);
    } catch (err) {
      setError(err.message);
    }
  }

  useEffect(() => {
    loadInitialState("");
  }, []);

  async function handleAsk(e) {
    e.preventDefault();
    const trimmed = question.trim();
    if (!trimmed) return;
    setLoading(true);
    setError("");
    setActionMsg("");
    try {
      const data = await submitQuery({
        question: trimmed,
        referenceDate: referenceDate.trim(),
        mode,
        history: chatHistory,
      });
      setResponse(data);
      setChatHistory((prev) => [
        ...prev,
        { role: "user", content: trimmed },
        { role: "assistant", content: data.answer },
      ]);
      const updatedProposals = await fetchProposals();
      setProposals(updatedProposals);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleApprove(proposalId) {
    setError("");
    setActionMsg("");
    try {
      const res = await approveProposal(proposalId);
      setActionMsg(res.message);
      await loadInitialState();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleReject(proposalId) {
    setError("");
    setActionMsg("");
    try {
      const res = await rejectProposal(proposalId);
      setActionMsg(res.message);
      await loadInitialState();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleReset() {
    setError("");
    setActionMsg("");
    try {
      await resetData();
      setResponse(null);
      setChatHistory([]);
      setHighlightedId("");
      await loadInitialState("");
      setRecordFilter("");
      setActionMsg("Repository reset to original CSV state.");
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleRecordSearch(val) {
    setRecordFilter(val);
    try {
      const r = await fetchRecords(val);
      setRecords(r);
    } catch (err) {
      setError(err.message);
    }
  }

  function focusRecord(recordId) {
    setHighlightedId(recordId);
    const el = document.getElementById(`row-${recordId}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }

  return (
    <div className="container">
      <header className="header">
        <div>
          <h1>Sales Operations AI Agent</h1>
          <p className="subtitle">
            Evidence-backed sales Q&A, playbook guidance, and human-approved date updates
          </p>
        </div>
        <div className="header-controls">
          {health && (
            <span
              className={`badge ${
                health.effective_mode === "gemini" ? "badge-gemini" : "badge-demo"
              }`}
            >
              {health.effective_mode === "gemini"
                ? `Gemini Live (${health.gemini_model})`
                : "Demo Mode (Simulated)"}
            </span>
          )}
          <select value={mode} onChange={(e) => setMode(e.target.value)} aria-label="Agent Mode">
            <option value="auto">Mode: Auto</option>
            <option value="gemini">Mode: Gemini Live</option>
            <option value="demo">Mode: Demo (Simulated)</option>
          </select>
          <button type="button" className="btn-secondary" onClick={handleReset}>
            Reset Data
          </button>
        </div>
      </header>

      {error && <div className="error-box">{error}</div>}
      {actionMsg && (
        <div className="card" style={{ borderColor: "#22c55e", padding: "12px 16px" }}>
          {actionMsg}
        </div>
      )}

      <div className="grid-2">
        <div>
          <section className="card">
            <h2>Ask a Sales Question</h2>
            <form onSubmit={handleAsk}>
              <div className="field" style={{ marginBottom: 12 }}>
                <label htmlFor="question-input">Question</label>
                <textarea
                  id="question-input"
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  placeholder="Ask about overdue follow-ups, December target progress, customer next steps, or request a follow-up date change..."
                />
              </div>
              <div className="form-row" style={{ alignItems: "flex-end" }}>
                <div className="field">
                  <label htmlFor="ref-date-input">Reference Date</label>
                  <input
                    id="ref-date-input"
                    type="date"
                    value={referenceDate}
                    onChange={(e) => setReferenceDate(e.target.value)}
                  />
                </div>
                <button type="submit" className="btn-primary" disabled={loading}>
                  {loading ? "Analyzing..." : "Ask Agent"}
                </button>
                {chatHistory.length > 0 && (
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => {
                      setChatHistory([]);
                      setResponse(null);
                    }}
                  >
                    Clear Chat ({Math.floor(chatHistory.length / 2)})
                  </button>
                )}
              </div>
            </form>

            <div className="chips">
              {EXAMPLE_QUESTIONS.map((q) => (
                <button
                  key={q}
                  type="button"
                  className="chip"
                  onClick={() => setQuestion(q)}
                >
                  {q}
                </button>
              ))}
            </div>
          </section>

          {response && (
            <section className="card">
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  marginBottom: 12,
                  flexWrap: "wrap",
                  gap: 8,
                }}
              >
                <h2 style={{ margin: 0 }}>Agent Response</h2>
                <span
                  className={`badge ${
                    response.simulated ? "badge-demo" : "badge-gemini"
                  }`}
                >
                  {response.simulated
                    ? "Simulated Demo Mode"
                    : `Live: ${response.model_name}`}
                </span>
              </div>

              <div className="answer-box">{response.answer}</div>

              {chatHistory.length > 2 && (
                <details style={{ marginTop: 12 }}>
                  <summary className="muted" style={{ cursor: "pointer" }}>
                    Conversation History ({Math.floor(chatHistory.length / 2)} turns)
                  </summary>
                  <div className="history-list">
                    {chatHistory.slice(0, -2).map((msg, idx) => (
                      <div key={idx} className={`history-item ${msg.role}`}>
                        <strong>{msg.role === "user" ? "You" : "Agent"}:</strong> {msg.content}
                      </div>
                    ))}
                  </div>
                </details>
              )}

              <div className="meta-section">
                {response.cited_record_ids.length > 0 && (
                  <div>
                    <div className="muted" style={{ marginBottom: 6 }}>
                      Cited Record IDs (click to highlight in table):
                    </div>
                    <div className="pill-list">
                      {response.cited_record_ids.map((id) => (
                        <button
                          key={id}
                          type="button"
                          className="pill-btn"
                          onClick={() => focusRecord(id)}
                        >
                          {id}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                {response.cited_playbook_sections.length > 0 && (
                  <div>
                    <div className="muted" style={{ marginBottom: 6 }}>
                      Cited Playbook Sections:
                    </div>
                    <div className="pill-list">
                      {response.cited_playbook_sections.map((sec) => (
                        <span key={sec} className="badge">
                          Playbook Section {sec}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {response.warnings.length > 0 && (
                  <div className="warning-box">
                    <strong>Data Flags & Omissions:</strong>
                    <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>
                      {response.warnings.map((w, i) => (
                        <li key={i}>{w}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {response.tool_calls.length > 0 && (
                  <details>
                    <summary className="muted" style={{ cursor: "pointer" }}>
                      Backend Tools Invoked ({response.tool_calls.length})
                    </summary>
                    <ul className="muted" style={{ marginTop: 6, paddingLeft: 18 }}>
                      {response.tool_calls.map((tc, idx) => (
                        <li key={idx}>
                          <code>{tc.tool_name}</code>({JSON.stringify(tc.arguments)})
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </div>
            </section>
          )}
        </div>

        <div>
          <section className="card">
            <h2>Follow-up Date Approvals</h2>
            {proposals.length === 0 ? (
              <p className="muted">
                No date-change proposals yet. Try asking: &ldquo;Change follow-up date for D-1002 to 2026-12-18&rdquo;.
              </p>
            ) : (
              proposals.map((p) => (
                <div key={p.proposal_id} className={`proposal-card ${p.status}`}>
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: 8,
                    }}
                  >
                    <strong>
                      {p.record_id} — {p.customer_name}
                    </strong>
                    <span
                      className={`badge ${
                        p.status === "approved"
                          ? "badge-success"
                          : p.status === "rejected"
                          ? "badge-danger"
                          : "badge-demo"
                      }`}
                    >
                      {p.status.toUpperCase()}
                    </span>
                  </div>
                  <div className="muted" style={{ marginTop: 6 }}>
                    Old date: <code>{p.old_date || "blank"}</code> &rarr; New date:{" "}
                    <code>{p.new_date}</code>
                  </div>
                  {p.status === "pending" && (
                    <div className="proposal-actions">
                      <button
                        type="button"
                        className="btn-approve"
                        onClick={() => handleApprove(p.proposal_id)}
                      >
                        Approve & Save
                      </button>
                      <button
                        type="button"
                        className="btn-reject"
                        onClick={() => handleReject(p.proposal_id)}
                      >
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              ))
            )}
          </section>
        </div>
      </div>

      <section className="card">
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 12,
            marginBottom: 12,
          }}
        >
          <h2 style={{ margin: 0 }}>Sales Records ({records.length})</h2>
          <input
            type="search"
            value={recordFilter}
            onChange={(e) => handleRecordSearch(e.target.value)}
            placeholder="Filter by ID, customer, owner, stage..."
            style={{ minWidth: 260 }}
          />
        </div>

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>ID</th>
                <th>Customer</th>
                <th>Owner</th>
                <th>Stage</th>
                <th>Value (INR)</th>
                <th>Next Follow-up</th>
                <th>Notes</th>
              </tr>
            </thead>
            <tbody>
              {records.map((r) => (
                <tr
                  key={r.record_id}
                  id={`row-${r.record_id}`}
                  className={highlightedId === r.record_id ? "highlighted" : ""}
                >
                  <td>
                    <code>{r.record_id}</code>
                  </td>
                  <td>
                    {r.customer_name}
                    <div className="muted">{r.city}</div>
                  </td>
                  <td>{r.owner_name || <span className="muted">Unassigned</span>}</td>
                  <td>{r.deal_stage}</td>
                  <td>{r.deal_value_inr.toLocaleString("en-IN")}</td>
                  <td>
                    <code>{r.next_follow_up_date || "—"}</code>
                  </td>
                  <td className="muted">{r.notes}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

