const langSelect = document.getElementById("global-lang");
const resultArea = document.getElementById("result-area");
let currentTrackingId = null;
let lastIdempotencyKey = null;

document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
    if (btn.dataset.tab === "officer") {
      loadReviewQueue();
    }
  });
});

document.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    document.getElementById("c-id").value = chip.dataset.id;
    document.getElementById("c-name").value = chip.dataset.name;
    const storyEl = document.getElementById("scenario-story");
    if (storyEl && chip.dataset.story) {
      storyEl.textContent = chip.dataset.story;
    }
  });
});

document.querySelectorAll(".sms-chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    document.getElementById("sms-input").value = chip.dataset.msg;
  });
});

function renderCase(data) {
  currentTrackingId = data.tracking_id;
  resultArea.classList.remove("hidden");
  document.getElementById("res-tracking").textContent = data.tracking_id;

  const stateBadge = document.getElementById("res-state");
  stateBadge.textContent = data.state;
  stateBadge.className = `badge ${data.state}`;

  const replayBadge = document.getElementById("res-replay");
  replayBadge.classList.toggle("hidden", !data.idempotency_replay);

  document.getElementById("res-message").textContent = data.plain_message;

  const breakdown = document.getElementById("res-breakdown");
  breakdown.innerHTML = "";
  const summary = data.summary || {};
  const fields = [
    ["District", summary.district || "Odisha"],
    ["Institution", summary.institution || "State Registry"],
    ["Deadline", summary.deadline || "2026-12-31"],
    ["Confidence", summary.confidence !== undefined ? `${Math.round(summary.confidence * 100)}%` : "-"],
  ];
  if (summary.recommended_scheme && summary.recommended_scheme !== "None") {
    fields.push(["Alternate Scheme", summary.recommended_scheme]);
  }
  fields.forEach(([label, val]) => {
    const div = document.createElement("div");
    div.className = "breakdown-item";
    div.innerHTML = `<strong>${label}</strong><span>${val}</span>`;
    breakdown.appendChild(div);
  });

  const tbody = document.getElementById("res-audit");
  tbody.innerHTML = "";
  data.audit_logs.forEach((entry) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${entry.timestamp.slice(0, 19).replace("T", " ")}</td>
      <td>${entry.actor}</td>
      <td>${entry.from_state || "-"} -> ${entry.to_state}</td>
      <td>${entry.reason}</td>
    `;
    tbody.appendChild(tr);
  });
}

async function submitCase(payload) {
  const res = await fetch("/api/cases", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) {
    alert(data.detail || "Request failed");
    return;
  }
  renderCase(data);
}

document.getElementById("citizen-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  lastIdempotencyKey = `web-${Date.now()}`;
  await submitCase({
    applicant_id: document.getElementById("c-id").value,
    applicant_name: document.getElementById("c-name").value,
    scheme_id: document.getElementById("c-scheme").value,
    language: langSelect.value,
    channel: "web",
    consent_granted: document.getElementById("c-consent").checked,
    idempotency_key: lastIdempotencyKey,
    simulate_failure: document.getElementById("c-failure").value,
  });
});

document.getElementById("c-idempotency-btn").addEventListener("click", async () => {
  if (!lastIdempotencyKey) {
    lastIdempotencyKey = `drop-${Date.now()}`;
  }
  await submitCase({
    applicant_id: document.getElementById("c-id").value,
    applicant_name: document.getElementById("c-name").value,
    scheme_id: document.getElementById("c-scheme").value,
    language: langSelect.value,
    channel: "web",
    consent_granted: document.getElementById("c-consent").checked,
    idempotency_key: lastIdempotencyKey,
    simulate_failure: document.getElementById("c-failure").value,
  });
});

document.getElementById("assisted-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  await submitCase({
    applicant_id: document.getElementById("a-id").value,
    applicant_name: document.getElementById("a-name").value,
    scheme_id: document.getElementById("a-scheme").value,
    language: langSelect.value,
    channel: "assisted",
    operator_id: document.getElementById("a-operator").value,
    consent_granted: document.getElementById("a-consent").checked,
    idempotency_key: `csc-${Date.now()}`,
  });
});

document.getElementById("sms-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const res = await fetch("/api/sms", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      message: document.getElementById("sms-input").value,
      language: langSelect.value,
    }),
  });
  const data = await res.json();
  document.getElementById("sms-reply").textContent = data.reply;
  if (data.case) {
    renderCase(data.case);
  }
});

document.getElementById("res-retry-btn").addEventListener("click", async () => {
  if (!currentTrackingId) return;
  const res = await fetch(`/api/cases/${currentTrackingId}/retry`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ simulate_failure: "normal" }),
  });
  const data = await res.json();
  if (!res.ok) {
    alert(data.detail || "Retry failed");
    return;
  }
  renderCase(data);
});

document.getElementById("res-withdraw-btn").addEventListener("click", async () => {
  if (!currentTrackingId) return;
  const res = await fetch(`/api/cases/${currentTrackingId}/consent/withdraw`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ actor: "citizen", reason: "Withdrawn from citizen portal" }),
  });
  const data = await res.json();
  if (!res.ok) {
    alert(data.detail || "Withdraw failed");
    return;
  }
  renderCase(data);
});

async function loadReviewQueue() {
  const res = await fetch("/api/review-queue");
  const data = await res.json();
  const container = document.getElementById("officer-queue");
  container.innerHTML = "";
  if (!data.review_queue.length) {
    container.innerHTML = "<div class='card'>No cases currently awaiting human review.</div>";
    return;
  }
  data.review_queue.forEach((item) => {
    const card = document.createElement("div");
    card.className = "card";
    card.innerHTML = `
      <div class="result-header">
        <strong>${item.tracking_id} — ${item.applicant_name} (${item.applicant_id})</strong>
        <span class="badge HUMAN_REVIEW">${item.decision_reason}</span>
      </div>
      <p class="plain-msg">${item.plain_message}</p>
      <div class="actions">
        <button class="btn primary" data-act="approve">Approve</button>
        <button class="btn danger" data-act="reject">Reject</button>
      </div>
    `;
    card.querySelectorAll("button").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const decision = btn.dataset.act;
        const note = prompt(`Enter officer note for ${decision}:`, "Verified against district register");
        if (!note) return;
        const revRes = await fetch(`/api/cases/${item.tracking_id}/review`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ officer_id: "OFF-ODISHA-01", decision, note }),
        });
        const updated = await revRes.json();
        renderCase(updated);
        loadReviewQueue();
      });
    });
    container.appendChild(card);
  });
}

document.getElementById("refresh-queue-btn").addEventListener("click", loadReviewQueue);
