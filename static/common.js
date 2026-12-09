const OFFLINE_KEY = "jan_sahayak_offline_v4";
const LANG_KEY = "jan_sahayak_lang";
const THEME_KEY = "jan_sahayak_theme";
const STUDENT_SESSION_KEY = "jan_sahayak_student_session";
const STUDENT_LAST_ACTIVE_KEY = "jan_sahayak_student_last_active";
const STUDENT_IDLE_LIMIT_MS = 5 * 60 * 1000;
const HEARTBEAT_INTERVAL_MS = 15000;

let currentCase = null;
let lastHeartbeatAt = 0;
let autoLoggingOut = false;

function hasStudentSession() {
  try {
    const raw = localStorage.getItem(STUDENT_SESSION_KEY);
    if (!raw) return false;
    const parsed = JSON.parse(raw);
    return !!(parsed && parsed.account);
  } catch {
    return false;
  }
}

async function performSilentStudentLogout() {
  if (autoLoggingOut) return;
  autoLoggingOut = true;
  localStorage.removeItem(STUDENT_SESSION_KEY);
  localStorage.removeItem(STUDENT_LAST_ACTIVE_KEY);
  try {
    await fetch("/api/logout", { method: "POST" });
  } catch {}
  const path = window.location.pathname;
  if (path === "/apply" || path === "/scholarships" || path === "/student-login") {
    window.location.href = "/student-login?expired=1";
  } else {
    window.dispatchEvent(new CustomEvent("studentSessionExpired"));
  }
}

async function verifyServerStudentSession() {
  if (!hasStudentSession()) return true;
  try {
    const res = await fetch("/api/auth/me");
    const data = await res.json();
    if (!data.authenticated || !data.user || data.user.role !== "student") {
      await performSilentStudentLogout();
      return false;
    }
    return true;
  } catch {
    return true;
  }
}

function checkStudentIdleTimeout() {
  if (!hasStudentSession()) return false;
  const last = parseInt(localStorage.getItem(STUDENT_LAST_ACTIVE_KEY) || "0", 10);
  if (last > 0 && Date.now() - last >= STUDENT_IDLE_LIMIT_MS) {
    performSilentStudentLogout();
    return true;
  }
  return false;
}

function markStudentActivity() {
  if (!hasStudentSession()) return;
  if (document.hidden || !document.hasFocus()) return;
  const now = Date.now();
  const prev = parseInt(localStorage.getItem(STUDENT_LAST_ACTIVE_KEY) || "0", 10);
  if (prev > 0 && now - prev >= STUDENT_IDLE_LIMIT_MS) {
    performSilentStudentLogout();
    return;
  }
  localStorage.setItem(STUDENT_LAST_ACTIVE_KEY, String(now));
  if (now - lastHeartbeatAt >= HEARTBEAT_INTERVAL_MS) {
    lastHeartbeatAt = now;
    fetch("/api/student/heartbeat", { method: "POST" })
      .then((res) => {
        if (res.status === 401) performSilentStudentLogout();
      })
      .catch(() => {});
  }
}

function initSilentStudentSessionMonitor() {
  if (hasStudentSession() && !localStorage.getItem(STUDENT_LAST_ACTIVE_KEY)) {
    localStorage.setItem(STUDENT_LAST_ACTIVE_KEY, String(Date.now()));
  }
  checkStudentIdleTimeout();
  ["mousemove", "mousedown", "keydown", "scroll", "touchstart", "click"].forEach((evt) => {
    window.addEventListener(evt, markStudentActivity, { passive: true });
  });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) {
      if (!checkStudentIdleTimeout()) verifyServerStudentSession();
    }
  });
  window.addEventListener("focus", () => {
    if (!checkStudentIdleTimeout()) verifyServerStudentSession();
  });
  setInterval(() => {
    if (!checkStudentIdleTimeout() && hasStudentSession() && !document.hidden && document.hasFocus()) {
      const last = parseInt(localStorage.getItem(STUDENT_LAST_ACTIVE_KEY) || "0", 10);
      if (Date.now() - last < 30000 && Date.now() - lastHeartbeatAt >= HEARTBEAT_INTERVAL_MS) {
        lastHeartbeatAt = Date.now();
        fetch("/api/student/heartbeat", { method: "POST" })
          .then((res) => {
            if (res.status === 401) performSilentStudentLogout();
          })
          .catch(() => {});
      }
    }
  }, 5000);
}

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function applyTheme(theme) {
  const chosen = ["skin", "white", "black"].includes(theme) ? theme : "skin";
  document.documentElement.setAttribute("data-theme", chosen);
  localStorage.setItem(THEME_KEY, chosen);
  document.querySelectorAll(".theme-pill").forEach((pill) => {
    pill.classList.toggle("active", pill.dataset.setTheme === chosen);
  });
}

applyTheme(localStorage.getItem(THEME_KEY) || "skin");

function mountThemeSwitcher() {
  const controls = document.querySelector(".header-controls");
  if (!controls || controls.querySelector(".theme-switcher")) return;
  const switcher = document.createElement("div");
  switcher.className = "theme-switcher";
  switcher.setAttribute("role", "group");
  switcher.setAttribute("aria-label", "Theme");
  switcher.innerHTML = `
    <button type="button" class="theme-pill" data-set-theme="skin"><span class="swatch"></span>Skin</button>
    <button type="button" class="theme-pill" data-set-theme="white"><span class="swatch"></span>White</button>
    <button type="button" class="theme-pill" data-set-theme="black"><span class="swatch"></span>Black</button>
  `;
  switcher.querySelectorAll(".theme-pill").forEach((btn) => {
    btn.addEventListener("click", () => applyTheme(btn.dataset.setTheme));
  });
  controls.prepend(switcher);
  applyTheme(localStorage.getItem(THEME_KEY) || "skin");
}

function getLangSelect() {
  return document.getElementById("global-lang");
}

function getSelectedLanguage() {
  const sel = getLangSelect();
  return sel ? sel.value : localStorage.getItem(LANG_KEY) || "en";
}

function getQueue() {
  try { return JSON.parse(localStorage.getItem(OFFLINE_KEY) || "[]"); } catch { return []; }
}

function setQueue(items) {
  localStorage.setItem(OFFLINE_KEY, JSON.stringify(items));
}

async function postJson(endpoint, payload) {
  if (!navigator.onLine) {
    const q = getQueue();
    q.push({ endpoint, payload });
    setQueue(q);
    alert("You appear offline. Request saved locally and will auto-sync when internet returns.");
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
      if (res.status === 401 && !endpoint.includes("/login") && hasStudentSession()) {
        await performSilentStudentLogout();
        return null;
      }
      alert(data.detail || "Request failed");
      return null;
    }
    if (hasStudentSession()) {
      localStorage.setItem(STUDENT_LAST_ACTIVE_KEY, String(Date.now()));
    }
    return data;
  } catch {
    const q = getQueue();
    q.push({ endpoint, payload });
    setQueue(q);
    alert("Network dropped. Request saved locally and will auto-sync automatically.");
    return null;
  }
}

async function autoSyncOfflineQueue() {
  if (!navigator.onLine) return;
  const q = getQueue();
  if (!q.length) return;
  const remaining = [];
  let last = null;
  for (const item of q) {
    try {
      const res = await fetch(item.endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(item.payload),
      });
      if (res.ok) {
        last = await res.json();
      } else {
        remaining.push(item);
      }
    } catch {
      remaining.push(item);
    }
  }
  setQueue(remaining);
  if (last && document.getElementById("result-area")) renderCase(last);
}

function renderStepper(data) {
  const stepper = document.getElementById("res-stepper");
  if (!stepper) return;
  const stages = data.roadmap_stages || [];
  if (!stages.length) {
    stepper.innerHTML = "";
    return;
  }
  stepper.innerHTML = stages
    .map((s) => {
      const icon = s.status === "done" ? "&#10003;" : s.status === "warn" ? "!" : escapeHtml(s.step);
      return `
        <div class="rm-node ${escapeHtml(s.status)}">
          <div class="rm-dot">${icon}</div>
          <div class="rm-title">${escapeHtml(s.title)}</div>
          <div class="rm-sub">${escapeHtml(s.subtitle)}</div>
        </div>
      `;
    })
    .join("");
}

function renderCase(data) {
  const resultArea = document.getElementById("result-area");
  if (!resultArea) return;
  currentCase = data;
  resultArea.classList.remove("hidden");
  document.getElementById("res-tracking").textContent = data.tracking_id;
  document.getElementById("res-type").textContent = data.case_type.toUpperCase();

  const stateBadge = document.getElementById("res-state");
  stateBadge.textContent = data.state;
  stateBadge.className = `badge ${data.state}`;

  const replayEl = document.getElementById("res-replay");
  if (replayEl) replayEl.classList.toggle("hidden", !data.idempotency_replay);

  document.getElementById("res-message").textContent = data.plain_message;
  renderStepper(data);

  const extra = document.getElementById("res-extra");
  if (extra) {
    extra.innerHTML = "";
    const bools = data.boolean_status || {};
    const boolKeys = Object.keys(bools);
    if (boolKeys.length) {
      const boolDiv = document.createElement("div");
      boolDiv.className = "rule-trace";
      boolDiv.style.marginBottom = "10px";
      boolDiv.innerHTML = boolKeys
        .map((k) => {
          const val = bools[k];
          const cls = val ? "eligible" : "almost_eligible";
          return `<span class="rule-chip ${cls}">${escapeHtml(k)}: ${val ? "TRUE" : "FALSE"}</span>`;
        })
        .join(" ");
      extra.appendChild(boolDiv);
    }
    const evals = (data.details && data.details.evaluations) || [];
    if (evals.length) {
      const wrap = document.createElement("div");
      wrap.className = "table-wrap";
      const tbl = document.createElement("table");
      tbl.className = "audit-table";
      tbl.innerHTML = "<thead><tr><th>Scholarship</th><th>Type</th><th>Status</th><th>Deadline</th><th>Summary</th></tr></thead><tbody></tbody>";
      const tb = tbl.querySelector("tbody");
      evals.forEach((ev) => {
        const failedChecks = (ev.rule_checks || []).filter((rc) => rc.verdict !== "PASS");
        const checksHtml = failedChecks
          .map((rc) => {
            const cls = rc.verdict === "FAIL" ? "not_eligible" : "almost_eligible";
            return `<span class="rule-chip ${cls}">${escapeHtml(rc.rule)}: ${escapeHtml(rc.verdict)}</span>`;
          })
          .join(" ");
        const tr = document.createElement("tr");
        tr.innerHTML = `
          <td>${escapeHtml(ev.name)}</td>
          <td>${escapeHtml(ev.scheme_type || "General")}</td>
          <td><span class="badge ${escapeHtml(ev.status)}">${escapeHtml(ev.status)}</span></td>
          <td>${escapeHtml(ev.deadline)}</td>
          <td>
            <div>${escapeHtml(ev.reason)}</div>
            ${checksHtml ? `<div class="rule-trace">${checksHtml}</div>` : ""}
          </td>
        `;
        tb.appendChild(tr);
      });
      wrap.appendChild(tbl);
      extra.appendChild(wrap);
    } else if (data.details && data.details.department_name) {
      extra.innerHTML = `<p><strong>Assigned Department:</strong> ${escapeHtml(data.details.department_name)} &middot; <strong>Helpline:</strong> ${escapeHtml(data.details.helpline)} &middot; <strong>SLA:</strong> ${escapeHtml(data.details.sla_hours)}h</p>`;
    }
  }

  const tbody = document.getElementById("res-audit");
  if (tbody) {
    tbody.innerHTML = "";
    data.audit_logs.forEach((entry) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `<td>${escapeHtml(entry.timestamp.slice(0, 19).replace("T", " "))}</td><td>${escapeHtml(entry.actor)}</td><td>${escapeHtml(entry.from_state || "-")} &rarr; ${escapeHtml(entry.to_state)}</td><td>${escapeHtml(entry.reason)}</td>`;
      tbody.appendChild(tr);
    });
  }
}

document.addEventListener("DOMContentLoaded", () => {
  mountThemeSwitcher();
  initSilentStudentSessionMonitor();
  const langSel = getLangSelect();
  if (langSel) {
    const saved = localStorage.getItem(LANG_KEY);
    if (saved) langSel.value = saved;
    langSel.addEventListener("change", () => localStorage.setItem(LANG_KEY, langSel.value));
  }

  autoSyncOfflineQueue();
  window.addEventListener("online", autoSyncOfflineQueue);

  const speakBtn = document.getElementById("speak-btn");
  if (speakBtn) {
    speakBtn.addEventListener("click", () => {
      if (!("speechSynthesis" in window) || !currentCase) return;
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(currentCase.plain_message);
      u.lang = { en: "en-IN", hi: "hi-IN", or: "or-IN", bn: "bn-IN" }[getSelectedLanguage()] || "en-IN";
      window.speechSynthesis.speak(u);
    });
  }

  const watchBtn = document.getElementById("res-watch-btn");
  if (watchBtn) {
    watchBtn.addEventListener("click", async () => {
      if (!currentCase) return;
      await postJson("/api/watchlists", {
        subscriber_id: currentCase.subject_id,
        subscriber_type: currentCase.case_type === "complaint" ? "public" : "student",
        target_type: "case",
        target_id: currentCase.tracking_id,
        channel: "sms",
        language: getSelectedLanguage(),
        consent_granted: true,
      });
      alert(`Subscribed ${currentCase.tracking_id} to Timely Alerts.`);
    });
  }

  const retryBtn = document.getElementById("res-retry-btn");
  if (retryBtn) {
    retryBtn.addEventListener("click", async () => {
      if (!currentCase) return;
      const data = await postJson(`/api/cases/${currentCase.tracking_id}/retry`, { simulate_outcome: "auto" });
      if (data) renderCase(data);
    });
  }

  const withdrawBtn = document.getElementById("res-withdraw-btn");
  if (withdrawBtn) {
    withdrawBtn.addEventListener("click", async () => {
      if (!currentCase) return;
      const data = await postJson(`/api/cases/${currentCase.tracking_id}/consent/withdraw`, {
        actor: "citizen",
        reason: "Withdrawn by user",
      });
      if (data) renderCase(data);
    });
  }

  async function refreshNotifBadge() {
    const badge = document.getElementById("notif-count");
    if (!badge) return;
    try {
      const res = await fetch("/api/alerts");
      if (res.ok) {
        const d = await res.json();
        badge.textContent = String((d.alerts || []).length);
      }
    } catch {}
  }
  refreshNotifBadge();
  setInterval(refreshNotifBadge, 5000);
});
