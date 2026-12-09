const OFFLINE_KEY = "jan_sahayak_offline_v2";
const langSelect = document.getElementById("global-lang");
const offlineToggle = document.getElementById("offline-toggle");
const offlineCountEl = document.getElementById("offline-count");
const resultArea = document.getElementById("result-area");

let currentCase = null;
let lastIdempotencyKey = null;

function getQueue() {
  try { return JSON.parse(localStorage.getItem(OFFLINE_KEY) || "[]"); } catch { return []; }
}

function setQueue(items) {
  localStorage.setItem(OFFLINE_KEY, JSON.stringify(items));
  offlineCountEl.textContent = String(items.length);
}

setQueue(getQueue());

async function postJson(endpoint, payload) {
  if (offlineToggle.checked || !navigator.onLine) {
    const q = getQueue();
    q.push({ endpoint, payload });
    setQueue(q);
    alert(`Queued offline (${q.length} pending). Click Sync when online.`);
    return null;
  }
  const res = await fetch(endpoint, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) {
    alert(data.detail || "Request failed");
    return null;
  }
  return data;
}

document.getElementById("sync-queue-btn").addEventListener("click", async () => {
  offlineToggle.checked = false;
  const q = getQueue();
  if (!q.length) return alert("Offline queue is empty.");
  let last = null;
  for (const item of q) {
    const data = await postJson(item.endpoint, item.payload);
    if (data) last = data;
  }
  setQueue([]);
  if (last) renderCase(last);
});

document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
    if (btn.dataset.tab === "officer") loadReviewQueue();
    if (btn.dataset.tab === "alerts") loadAlertsBoard();
  });
});

document.querySelectorAll(".chip").forEach((c) => {
  c.addEventListener("click", () => {
    document.getElementById("v-id").value = c.dataset.id;
    document.getElementById("v-name").value = c.dataset.name;
  });
});

document.querySelectorAll(".grv-chip").forEach((c) => {
  c.addEventListener("click", () => {
    document.getElementById("c-state").value = c.dataset.state;
    document.getElementById("c-district").value = c.dataset.district;
    document.getElementById("c-pin").value = c.dataset.pin;
    document.getElementById("c-area").value = c.dataset.area;
    document.getElementById("c-text").value = c.dataset.text;
    langSelect.value = c.dataset.lang;
  });
});

document.querySelectorAll(".sms-chip").forEach((c) => {
  c.addEventListener("click", () => {
    document.getElementById("sms-input").value = c.dataset.msg;
  });
});

document.getElementById("speak-btn").addEventListener("click", () => {
  if (!("speechSynthesis" in window) || !currentCase) return;
  window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(currentCase.plain_message);
  u.lang = { en: "en-IN", hi: "hi-IN", or: "or-IN", bn: "bn-IN" }[langSelect.value] || "en-IN";
  window.speechSynthesis.speak(u);
});

function renderCase(data) {
  currentCase = data;
  resultArea.classList.remove("hidden");
  document.getElementById("res-tracking").textContent = data.tracking_id;
  document.getElementById("res-type").textContent = data.case_type.toUpperCase();

  const stateBadge = document.getElementById("res-state");
  stateBadge.textContent = data.state;
  stateBadge.className = `badge ${data.state}`;
  document.getElementById("res-replay").classList.toggle("hidden", !data.idempotency_replay);
  document.getElementById("res-message").textContent = data.plain_message;

  const extra = document.getElementById("res-extra");
  extra.innerHTML = "";
  const evals = (data.details && data.details.evaluations) || [];
  if (evals.length) {
    const tbl = document.createElement("table");
    tbl.className = "audit-table";
    tbl.innerHTML = "<thead><tr><th>Scholarship</th><th>Status</th><th>Deadline</th><th>Reason</th><th>Alert</th></tr></thead><tbody></tbody>";
    const tb = tbl.querySelector("tbody");
    evals.forEach((ev) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${ev.name}</td>
        <td><span class="badge ${ev.status}">${ev.status}</span></td>
        <td>${ev.deadline}</td>
        <td>${ev.reason}</td>
        <td><button type="button" class="btn small">Watch</button></td>
      `;
      tr.querySelector("button").addEventListener("click", async () => {
        await postJson("/api/watchlists", {
          subscriber_id: data.subject_id,
          subscriber_type: "student",
          target_type: "scholarship",
          target_id: ev.scholarship_id,
          channel: "sms",
          language: langSelect.value,
          consent_granted: true,
        });
        alert(`Added ${ev.name} to Timely Alerts.`);
      });
      tb.appendChild(tr);
    });
    extra.appendChild(tbl);
  } else if (data.details && data.details.department_name) {
    extra.innerHTML = `<p><strong>Department:</strong> ${data.details.department_name} · <strong>Helpline:</strong> ${data.details.helpline} · <strong>SLA:</strong> ${data.details.sla_hours}h</p>`;
  }

  const tbody = document.getElementById("res-audit");
  tbody.innerHTML = "";
  data.audit_logs.forEach((entry) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${entry.timestamp.slice(0, 19).replace("T", " ")}</td><td>${entry.actor}</td><td>${entry.from_state || "-"} -> ${entry.to_state}</td><td>${entry.reason}</td>`;
    tbody.appendChild(tr);
  });
}

document.getElementById("verify-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  lastIdempotencyKey = `ver-${Date.now()}`;
  const data = await postJson("/api/verifications", {
    student_id: document.getElementById("v-id").value,
    applicant_name: document.getElementById("v-name").value,
    language: langSelect.value,
    channel: "web",
    consent_granted: document.getElementById("v-consent").checked,
    idempotency_key: lastIdempotencyKey,
    simulate_outcome: document.getElementById("v-sim").value,
  });
  if (data) renderCase(data);
});

document.getElementById("v-idempotency-btn").addEventListener("click", async () => {
  if (!lastIdempotencyKey) lastIdempotencyKey = `ver-drop-${Date.now()}`;
  const data = await postJson("/api/verifications", {
    student_id: document.getElementById("v-id").value,
    applicant_name: document.getElementById("v-name").value,
    language: langSelect.value,
    channel: "web",
    consent_granted: document.getElementById("v-consent").checked,
    idempotency_key: lastIdempotencyKey,
    simulate_outcome: document.getElementById("v-sim").value,
  });
  if (data) renderCase(data);
});

document.getElementById("complaint-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const data = await postJson("/api/complaints", {
    citizen_name: document.getElementById("c-name").value,
    state: document.getElementById("c-state").value,
    district: document.getElementById("c-district").value,
    pin_code: document.getElementById("c-pin").value || null,
    area_type: document.getElementById("c-area").value,
    language: langSelect.value,
    channel: "web",
    complaint_text: document.getElementById("c-text").value,
    consent_granted: document.getElementById("c-consent").checked,
    idempotency_key: `cmp-${Date.now()}`,
  });
  if (data) renderCase(data);
});

document.getElementById("watchlist-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const data = await postJson("/api/watchlists", {
    subscriber_id: document.getElementById("w-sub").value,
    subscriber_type: document.getElementById("w-subtype").value,
    target_type: document.getElementById("w-target-type").value,
    target_id: document.getElementById("w-target-id").value,
    channel: document.getElementById("w-channel").value,
    language: langSelect.value,
    consent_granted: document.getElementById("w-consent").checked,
  });
  if (data) loadAlertsBoard();
});

document.getElementById("run-alerts-btn").addEventListener("click", async () => {
  const res = await fetch("/api/alerts/run", { method: "POST" });
  const data = await res.json();
  alert(`Morning Alert Job: ${data.sent_count} sent, ${data.skipped_count} skipped (frequency cap / opt-out).`);
  loadAlertsBoard();
});

async function loadAlertsBoard() {
  const res = await fetch("/api/alerts");
  const data = await res.json();
  const board = document.getElementById("alerts-board");
  board.innerHTML = "";
  data.watchlists.forEach((w) => {
    const div = document.createElement("div");
    div.className = "card";
    div.innerHTML = `
      <strong>${w.subscriber_id} (${w.subscriber_type})</strong> -> ${w.target_type}: ${w.target_id} [${w.channel}]
      ${w.opted_out ? "<span class='badge REJECTED'>OPTED OUT</span>" : "<button class='btn small danger'>Opt Out</button>"}
    `;
    const btn = div.querySelector("button");
    if (btn) {
      btn.addEventListener("click", async () => {
        await fetch(`/api/watchlists/${w.watchlist_id}/opt-out`, { method: "POST" });
        loadAlertsBoard();
      });
    }
    board.appendChild(div);
  });
  data.alerts.forEach((a) => {
    const div = document.createElement("div");
    div.className = "plain-msg";
    div.textContent = `[${a.sent_at.slice(0, 19)}] ${a.subscriber_id} — ${a.message}`;
    board.appendChild(div);
  });
}

document.getElementById("sms-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const data = await postJson("/api/sms", {
    message: document.getElementById("sms-input").value,
    language: langSelect.value,
  });
  if (!data) return;
  document.getElementById("sms-reply").textContent = data.reply;
  if (data.case) renderCase(data.case);
});

document.getElementById("assisted-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const data = await postJson("/api/verifications", {
    student_id: document.getElementById("a-id").value,
    applicant_name: document.getElementById("a-name").value,
    language: langSelect.value,
    channel: "assisted",
    operator_id: document.getElementById("a-operator").value,
    consent_granted: document.getElementById("a-consent").checked,
    idempotency_key: `csc-${Date.now()}`,
  });
  if (data) renderCase(data);
});

document.getElementById("res-watch-btn").addEventListener("click", async () => {
  if (!currentCase) return;
  await postJson("/api/watchlists", {
    subscriber_id: currentCase.subject_id,
    subscriber_type: currentCase.case_type === "complaint" ? "public" : "student",
    target_type: "case",
    target_id: currentCase.tracking_id,
    channel: "sms",
    language: langSelect.value,
    consent_granted: true,
  });
  alert(`Subscribed ${currentCase.tracking_id} to Timely Alerts.`);
});

document.getElementById("res-retry-btn").addEventListener("click", async () => {
  if (!currentCase) return;
  const data = await postJson(`/api/cases/${currentCase.tracking_id}/retry`, { simulate_outcome: "auto" });
  if (data) renderCase(data);
});

document.getElementById("res-withdraw-btn").addEventListener("click", async () => {
  if (!currentCase) return;
  const data = await postJson(`/api/cases/${currentCase.tracking_id}/consent/withdraw`, {
    actor: "citizen",
    reason: "Withdrawn by user",
  });
  if (data) renderCase(data);
});

async function loadReviewQueue() {
  const res = await fetch("/api/review-queue");
  const data = await res.json();
  const container = document.getElementById("officer-queue");
  container.innerHTML = "";
  if (!data.review_queue.length) {
    container.innerHTML = "<div class='card'>No cases awaiting human review.</div>";
    return;
  }
  data.review_queue.forEach((item) => {
    const card = document.createElement("div");
    card.className = "card";
    card.innerHTML = `
      <div class="result-header">
        <strong>${item.tracking_id} (${item.case_type}) — ${item.applicant_name}</strong>
        <span class="badge HUMAN_REVIEW">${item.decision_reason}</span>
      </div>
      <p class="plain-msg">${item.plain_message}</p>
      <div class="actions">
        <button class="btn primary" data-act="approve">Approve</button>
        <button class="btn danger" data-act="reject">Reject (Reason Required)</button>
      </div>
    `;
    card.querySelectorAll("button").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const decision = btn.dataset.act;
        const note = prompt(`Enter written reason for ${decision}:`, "Verified against district register");
        if (!note || note.trim().length < 3) return alert("A written reason is required.");
        const updated = await postJson(`/api/cases/${item.tracking_id}/review`, {
          officer_id: "OFF-ODISHA-01",
          decision,
          note: note.trim(),
        });
        if (updated) {
          renderCase(updated);
          loadReviewQueue();
        }
      });
    });
    container.appendChild(card);
  });
}

document.getElementById("refresh-queue-btn").addEventListener("click", loadReviewQueue);
