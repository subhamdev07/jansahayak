const OFFLINE_KEY = "jan_sahayak_offline_queue";
const langSelect = document.getElementById("global-lang");
const offlineToggle = document.getElementById("offline-toggle");
const offlineCountEl = document.getElementById("offline-count");
const resultArea = document.getElementById("result-area");

let currentTrackingId = null;
let lastIdempotencyKey = null;
let lastPlainMessage = "";

function getOfflineQueue() {
  try {
    return JSON.parse(localStorage.getItem(OFFLINE_KEY) || "[]");
  } catch {
    return [];
  }
}

function saveOfflineQueue(items) {
  localStorage.setItem(OFFLINE_KEY, JSON.stringify(items));
  offlineCountEl.textContent = String(items.length);
}

saveOfflineQueue(getOfflineQueue());

function enqueueOfflineRequest(endpoint, payload) {
  const queue = getOfflineQueue();
  queue.push({ endpoint, payload, queued_at: new Date().toISOString() });
  saveOfflineQueue(queue);
  alert(`Offline Mode: Request safely queued locally (${queue.length} pending). Click "Sync Now" when online.`);
}

async function syncOfflineQueue() {
  const queue = getOfflineQueue();
  if (!queue.length) {
    alert("Offline queue is empty.");
    return;
  }
  const remaining = [];
  let lastData = null;
  for (const item of queue) {
    try {
      const res = await fetch(item.endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(item.payload),
      });
      if (res.ok) {
        lastData = await res.json();
      } else {
        remaining.push(item);
      }
    } catch {
      remaining.push(item);
    }
  }
  saveOfflineQueue(remaining);
  if (lastData) {
    renderCase(lastData);
  }
  alert(`Synced ${queue.length - remaining.length} request(s) and cleared synced local storage.`);
}

document.getElementById("sync-queue-btn").addEventListener("click", () => {
  offlineToggle.checked = false;
  syncOfflineQueue();
});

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

document.querySelectorAll(".grv-chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    document.getElementById("g-state").value = chip.dataset.state;
    document.getElementById("g-district").value = chip.dataset.district;
    document.getElementById("g-pin").value = chip.dataset.pin || "";
    document.getElementById("g-area").value = chip.dataset.area || "auto";
    document.getElementById("g-text").value = chip.dataset.text;
    langSelect.value = chip.dataset.lang;
  });
});

document.querySelectorAll(".sms-chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    document.getElementById("sms-input").value = chip.dataset.msg;
  });
});

document.getElementById("ocr-file").addEventListener("change", (e) => {
  const file = e.target.files[0];
  const statusEl = document.getElementById("ocr-status");
  if (!file) return;
  const img = new Image();
  const reader = new FileReader();
  reader.onload = (ev) => {
    img.onload = () => {
      const canvas = document.createElement("canvas");
      const scale = Math.min(1, 800 / img.width);
      canvas.width = Math.round(img.width * scale);
      canvas.height = Math.round(img.height * scale);
      const ctx = canvas.getContext("2d");
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      const compressedBytes = Math.round(canvas.toDataURL("image/jpeg", 0.6).length * 0.75 / 1024);
      const origKb = Math.max(1, Math.round(file.size / 1024));
      statusEl.innerHTML = `<strong>Compressed &amp; Ready</strong><span>${origKb} KB -> ~${compressedBytes} KB. Minor spelling typos tolerated via pop-up check.</span>`;
    };
    img.src = ev.target.result;
  };
  reader.readAsDataURL(file);
});

function speakPlainMessage() {
  if (!("speechSynthesis" in window) || !lastPlainMessage) {
    alert("Voice synthesis is unavailable in this browser.");
    return;
  }
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(lastPlainMessage);
  const langMap = { en: "en-IN", hi: "hi-IN", or: "or-IN", bn: "bn-IN" };
  utterance.lang = langMap[langSelect.value] || "en-IN";
  window.speechSynthesis.speak(utterance);
}

document.getElementById("speak-btn").addEventListener("click", speakPlainMessage);

function renderCase(data) {
  currentTrackingId = data.tracking_id;
  lastPlainMessage = data.plain_message;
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
  const fields = [];
  if (summary.department_name) {
    fields.push(["Department", summary.department_name]);
    fields.push(["Category", summary.canonical_category || "-"]);
    fields.push(["Helpline", summary.helpline || "181"]);
    fields.push(["SLA", `${summary.sla_hours || 48} hours`]);
  } else {
    fields.push(["District", summary.district || "Odisha"]);
    fields.push(["Institution", summary.institution || "State Registry"]);
    fields.push(["Deadline", summary.deadline || "2026-12-31"]);
    fields.push(["Confidence", summary.confidence !== undefined ? `${Math.round(summary.confidence * 100)}%` : "-"]);
    if (summary.recommended_scheme && summary.recommended_scheme !== "None") {
      fields.push(["Alternate Scheme", summary.recommended_scheme]);
    }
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

async function postJson(endpoint, payload) {
  if (offlineToggle.checked || !navigator.onLine) {
    enqueueOfflineRequest(endpoint, payload);
    return null;
  }
  try {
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
  } catch {
    enqueueOfflineRequest(endpoint, payload);
    return null;
  }
}

document.getElementById("citizen-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  lastIdempotencyKey = `web-${Date.now()}`;
  const data = await postJson("/api/cases", {
    applicant_id: document.getElementById("c-id").value,
    applicant_name: document.getElementById("c-name").value,
    scheme_id: document.getElementById("c-scheme").value,
    language: langSelect.value,
    channel: "web",
    consent_granted: document.getElementById("c-consent").checked,
    idempotency_key: lastIdempotencyKey,
    simulate_failure: document.getElementById("c-failure").value,
  });
  if (data) renderCase(data);
});

document.getElementById("c-idempotency-btn").addEventListener("click", async () => {
  if (!lastIdempotencyKey) {
    lastIdempotencyKey = `drop-${Date.now()}`;
  }
  const data = await postJson("/api/cases", {
    applicant_id: document.getElementById("c-id").value,
    applicant_name: document.getElementById("c-name").value,
    scheme_id: document.getElementById("c-scheme").value,
    language: langSelect.value,
    channel: "web",
    consent_granted: document.getElementById("c-consent").checked,
    idempotency_key: lastIdempotencyKey,
    simulate_failure: document.getElementById("c-failure").value,
  });
  if (data) renderCase(data);
});

document.getElementById("grievance-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const data = await postJson("/api/grievances", {
    citizen_name: document.getElementById("g-name").value,
    state: document.getElementById("g-state").value,
    district: document.getElementById("g-district").value,
    pin_code: document.getElementById("g-pin").value || null,
    area_type: document.getElementById("g-area").value,
    language: langSelect.value,
    complaint_text: document.getElementById("g-text").value,
    channel: "web",
    consent_granted: document.getElementById("g-consent").checked,
    idempotency_key: `grv-${Date.now()}`,
  });
  if (data) renderCase(data);
});

document.getElementById("assisted-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const data = await postJson("/api/cases", {
    applicant_id: document.getElementById("a-id").value,
    applicant_name: document.getElementById("a-name").value,
    scheme_id: document.getElementById("a-scheme").value,
    language: langSelect.value,
    channel: "assisted",
    operator_id: document.getElementById("a-operator").value,
    consent_granted: document.getElementById("a-consent").checked,
    idempotency_key: `csc-${Date.now()}`,
  });
  if (data) renderCase(data);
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
  const data = await postJson(`/api/cases/${currentTrackingId}/retry`, {
    simulate_failure: "normal",
  });
  if (data) renderCase(data);
});

document.getElementById("res-withdraw-btn").addEventListener("click", async () => {
  if (!currentTrackingId) return;
  const data = await postJson(`/api/cases/${currentTrackingId}/consent/withdraw`, {
    actor: "citizen",
    reason: "Withdrawn from Jan Sahayak portal",
  });
  if (data) renderCase(data);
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
