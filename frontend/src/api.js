const API_BASE = "/api";

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
    ...options,
  });

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `Request failed with status ${res.status}`);
  }
  return data;
}

export function fetchHealth() {
  return request("/health");
}

export function fetchRecords(query = "") {
  const qs = query ? `?q=${encodeURIComponent(query)}` : "";
  return request(`/records${qs}`);
}

export function fetchProposals() {
  return request("/proposals");
}

export function submitQuery({ question, referenceDate, mode, history = [] }) {
  return request("/query", {
    method: "POST",
    body: JSON.stringify({
      question,
      reference_date: referenceDate || null,
      mode: mode || null,
      history,
    }),
  });
}

export function approveProposal(proposalId) {
  return request(`/proposals/${encodeURIComponent(proposalId)}/approve`, {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export function rejectProposal(proposalId) {
  return request(`/proposals/${encodeURIComponent(proposalId)}/reject`, {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export function resetData() {
  return request("/reset", { method: "POST" });
}

