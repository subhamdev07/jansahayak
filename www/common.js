const OFFLINE_KEY = "jan_sahayak_offline_v4";
const OFFLINE_IDB_NAME = "jan_sahayak_offline_db";
const OFFLINE_IDB_STORE = "queue";
const API_BASE_KEY = "jan_sahayak_api_base";
const LANG_KEY = "jan_sahayak_lang";
const THEME_KEY = "jan_sahayak_theme";
const STUDENT_SESSION_KEY = "jan_sahayak_student_session";
const STUDENT_LAST_ACTIVE_KEY = "jan_sahayak_student_last_active";
const NATIVE_TOKEN_KEY = "jan_sahayak_native_token";
const STUDENT_IDLE_LIMIT_MS = 5 * 60 * 1000;
const HEARTBEAT_INTERVAL_MS = 15000;

function saveNativeToken(token) {
  if (token) localStorage.setItem(NATIVE_TOKEN_KEY, token);
}

function clearNativeToken() {
  localStorage.removeItem(NATIVE_TOKEN_KEY);
}

function getNativeToken() {
  return localStorage.getItem(NATIVE_TOKEN_KEY) || "";
}

function apiFetch(endpoint, options = {}) {
  const opts = { credentials: "include", ...options };
  const headers = new Headers(opts.headers || {});
  const tok = getNativeToken();
  if (tok && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${tok}`);
  }
  opts.headers = headers;
  return fetch(apiUrl(endpoint), opts);
}

function isCapacitorNative() {
  return !!(window.Capacitor && typeof window.Capacitor.isNativePlatform === "function" && window.Capacitor.isNativePlatform());
}

async function clearOfflineDbStore() {
  try {
    const db = await openOfflineDb();
    await new Promise((resolve, reject) => {
      const tx = db.transaction(OFFLINE_IDB_STORE, "readwrite");
      tx.objectStore(OFFLINE_IDB_STORE).clear();
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
    db.close();
  } catch {}
}

async function disableCapacitorSwAndCaches() {
  try {
    if ("serviceWorker" in navigator) {
      const regs = await navigator.serviceWorker.getRegistrations();
      await Promise.all(regs.map((r) => r.unregister()));
    }
  } catch {}
  try {
    if ("caches" in window) {
      const keys = await caches.keys();
      await Promise.all(keys.map((k) => caches.delete(k)));
    }
  } catch {}
}

async function clearUserClientState(options = {}) {
  const { clearOfflineQueue = true } = options;
  localStorage.removeItem(STUDENT_SESSION_KEY);
  localStorage.removeItem(STUDENT_LAST_ACTIVE_KEY);
  clearNativeToken();
  if (clearOfflineQueue) {
    localStorage.removeItem(OFFLINE_KEY);
    await clearOfflineDbStore();
  }
  if (isCapacitorNative()) {
    await disableCapacitorSwAndCaches();
  }
}

window.saveNativeToken = saveNativeToken;
window.clearNativeToken = clearNativeToken;
window.clearUserClientState = clearUserClientState;
window.apiFetch = apiFetch;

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
  await clearUserClientState();
  try {
    await apiFetch("/api/logout", { method: "POST" });
  } catch {}
  const path = window.location.pathname;
  if (path === "/apply" || path === "/scholarships" || path === "/student-login") {
    window.location.href = "./login.html?expired=1";
  } else {
    window.dispatchEvent(new CustomEvent("studentSessionExpired"));
  }
}

async function verifyServerStudentSession() {
  if (!hasStudentSession()) return true;
  try {
    const res = await apiFetch("/api/auth/me");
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
    apiFetch("/api/student/heartbeat", { method: "POST" })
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
        apiFetch("/api/student/heartbeat", { method: "POST" })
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
    <button type="button" class="theme-pill" data-set-theme="skin"><span class="swatch"></span><span data-i18n="theme_skin">Skin</span></button>
    <button type="button" class="theme-pill" data-set-theme="white"><span class="swatch"></span><span data-i18n="theme_white">White</span></button>
    <button type="button" class="theme-pill" data-set-theme="black"><span class="swatch"></span><span data-i18n="theme_black">Black</span></button>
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

function getApiBase() {
  const saved = (localStorage.getItem(API_BASE_KEY) || "").trim().replace(/\/+$/, "");
  if (saved) return saved;
  if (isCapacitorNative()) {
    const origin = window.location && window.location.origin ? window.location.origin : "";
    if (/^https?:\/\//i.test(origin) && !/^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/i.test(origin)) {
      return "";
    }
    return "https://jansahayak-nine.vercel.app";
  }
  return "";
}

function apiUrl(endpoint) {
  if (/^https?:\/\//i.test(endpoint)) return endpoint;
  const base = getApiBase();
  return base ? `${base}${endpoint}` : endpoint;
}

function isQueueableEndpoint(endpoint) {
  return ["/api/complaints", "/api/verifications", "/api/watchlists", "/api/ocr-fallback"].some((p) =>
    endpoint.startsWith(p)
  );
}

function getQueue() {
  try { return JSON.parse(localStorage.getItem(OFFLINE_KEY) || "[]"); } catch { return []; }
}

function setQueue(items) {
  localStorage.setItem(OFFLINE_KEY, JSON.stringify(items));
}

function openOfflineDb() {
  return new Promise((resolve, reject) => {
    if (!("indexedDB" in window)) return reject(new Error("IndexedDB unavailable"));
    const req = indexedDB.open(OFFLINE_IDB_NAME, 1);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(OFFLINE_IDB_STORE)) {
        db.createObjectStore(OFFLINE_IDB_STORE, { keyPath: "id", autoIncrement: true });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function enqueueOfflineItem(endpoint, payload) {
  const entry = { endpoint, payload, queuedAt: Date.now() };
  try {
    const db = await openOfflineDb();
    await new Promise((resolve, reject) => {
      const tx = db.transaction(OFFLINE_IDB_STORE, "readwrite");
      tx.objectStore(OFFLINE_IDB_STORE).add(entry);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
    db.close();
  } catch {
    const q = getQueue();
    q.push(entry);
    setQueue(q);
  }
}

async function listOfflineItems() {
  try {
    const db = await openOfflineDb();
    const items = await new Promise((resolve, reject) => {
      const tx = db.transaction(OFFLINE_IDB_STORE, "readonly");
      const req = tx.objectStore(OFFLINE_IDB_STORE).getAll();
      req.onsuccess = () => resolve(req.result || []);
      req.onerror = () => reject(req.error);
    });
    db.close();
    return items;
  } catch {
    return getQueue();
  }
}

async function deleteOfflineItem(id) {
  try {
    const db = await openOfflineDb();
    await new Promise((resolve, reject) => {
      const tx = db.transaction(OFFLINE_IDB_STORE, "readwrite");
      tx.objectStore(OFFLINE_IDB_STORE).delete(id);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
    db.close();
  } catch {}
}

async function postJson(endpoint, payload) {
  const tr = window.t || ((k) => k);
  if (!navigator.onLine) {
    if (isQueueableEndpoint(endpoint)) {
      await enqueueOfflineItem(endpoint, payload);
      alert(tr("common_offline_queued"));
    } else {
      alert(tr("common_offline_need_net"));
    }
    return null;
  }
  try {
    const res = await apiFetch(endpoint, {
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
      alert(data.detail || tr("common_req_failed"));
      return null;
    }
    if (hasStudentSession()) {
      localStorage.setItem(STUDENT_LAST_ACTIVE_KEY, String(Date.now()));
    }
    return data;
  } catch {
    if (isQueueableEndpoint(endpoint)) {
      await enqueueOfflineItem(endpoint, payload);
      alert(tr("common_network_dropped"));
    } else {
      alert(tr("common_network_retry"));
    }
    return null;
  }
}

async function autoSyncOfflineQueue() {
  if (!navigator.onLine) return;
  const idbItems = await listOfflineItems();
  const lsItems = getQueue();
  if (!idbItems.length && !lsItems.length) return;
  let last = null;
  for (const item of idbItems) {
    try {
      const res = await apiFetch(item.endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(item.payload),
      });
      if (res.ok) {
        last = await res.json();
        if (item.id !== undefined) await deleteOfflineItem(item.id);
      }
    } catch {}
  }
  if (lsItems.length) {
    const remaining = [];
    for (const item of lsItems) {
      try {
        const res = await apiFetch(item.endpoint, {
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
  }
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
    .map((raw) => {
      const s = window.translateRoadmapStage ? window.translateRoadmapStage(raw) : raw;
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
      const trFn = window.t || ((k) => k);
      tbl.innerHTML = `<thead><tr><th>${escapeHtml(trFn("th_scholarship"))}</th><th>${escapeHtml(trFn("th_type"))}</th><th>${escapeHtml(trFn("th_status"))}</th><th>${escapeHtml(trFn("th_deadline"))}</th><th>${escapeHtml(trFn("th_summary"))}</th></tr></thead><tbody></tbody>`;
      const tb = tbl.querySelector("tbody");
      evals.forEach((ev) => {
        const failedChecks = (ev.rule_checks || []).filter((rc) => rc.verdict !== "PASS");
        const checksHtml = failedChecks
          .map((rc) => {
            const cls = rc.verdict === "FAIL" ? "not_eligible" : "almost_eligible";
            return `<span class="rule-chip ${cls}">${escapeHtml(rc.rule)}: ${escapeHtml(rc.verdict)}</span>`;
          })
          .join(" ");
        const ts = window.translateScholarship
          ? window.translateScholarship({ scholarship_id: ev.scholarship_id, name: ev.name, scheme_type: ev.scheme_type || "General" })
          : { name: ev.name, scheme_type: ev.scheme_type || "General" };
        const tr = document.createElement("tr");
        tr.innerHTML = `
          <td>${escapeHtml(ts.name)}</td>
          <td>${escapeHtml(ts.scheme_type)}</td>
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
      const trFn = window.t || ((k) => k);
      const urg = data.details.urgent ? trFn("common_urgent") : trFn("common_normal");
      const sev = data.details.severity ? ` &middot; <strong>${escapeHtml(trFn("common_severity"))}</strong> ${escapeHtml(data.details.severity)}` : "";
      const src = data.details.decision_source ? ` &middot; <strong>${escapeHtml(trFn("common_engine"))}</strong> ${escapeHtml(data.details.decision_source)}` : "";
      extra.innerHTML = `<p><strong>${escapeHtml(trFn("common_dept_assigned"))}</strong> ${escapeHtml(data.details.department_name)} &middot; <strong>${escapeHtml(trFn("common_helpline"))}</strong> ${escapeHtml(data.details.helpline)} &middot; <strong>${escapeHtml(trFn("common_sla"))}</strong> ${escapeHtml(data.details.sla_hours)}h &middot; <strong>${escapeHtml(trFn("common_priority"))}</strong> ${escapeHtml(urg)}${sev}${src}</p>`;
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

function runApplyUiTranslations(lang) {
  const UI_TRANSLATIONS = window.UI_TRANSLATIONS || {};
  if (typeof window.applyUiTranslations === "function" && UI_TRANSLATIONS) {
    window.applyUiTranslations(lang);
  }
}

function mountMobileNav() {
  const path = window.location.pathname;
  if (path.startsWith("/officer") || document.querySelector(".mobile-nav")) return;
  const nav = document.createElement("nav");
  nav.className = "mobile-nav";
  nav.setAttribute("aria-label", "Mobile navigation");
  const links = [
    { href: "./index.html", key: "nav_home", match: (p) => p === "/" },
    { href: "./schemes.html", key: "nav_schemes", match: (p) => p.startsWith("/schemes") || p.startsWith("/scholarships") || p.startsWith("/apply") },
    { href: "./complaints.html", key: "nav_complaints", match: (p) => p.startsWith("/complaints") },
    { href: "./track.html", key: "nav_track", match: (p) => p.startsWith("/track") },
  ];
  nav.innerHTML = links
    .map((l) => `<a href="${l.href}" class="${l.match(path) ? "active" : ""}" data-i18n="${l.key}"></a>`)
    .join("");
  document.body.appendChild(nav);
}

document.addEventListener("DOMContentLoaded", () => {
  mountThemeSwitcher();
  mountMobileNav();
  initSilentStudentSessionMonitor();
  const langSel = getLangSelect();
  if (langSel) {
    const saved = localStorage.getItem(LANG_KEY);
    if (saved) langSel.value = saved;
    runApplyUiTranslations(langSel.value);
    langSel.addEventListener("change", () => {
      localStorage.setItem(LANG_KEY, langSel.value);
      runApplyUiTranslations(langSel.value);
    });
  } else {
    runApplyUiTranslations(localStorage.getItem(LANG_KEY) || "en");
  }

  autoSyncOfflineQueue();
  window.addEventListener("online", autoSyncOfflineQueue);
  if (isCapacitorNative()) {
    disableCapacitorSwAndCaches();
    verifyServerStudentSession();
    document.addEventListener("resume", async () => {
      await disableCapacitorSwAndCaches();
      await verifyServerStudentSession();
    });
  } else if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/static/sw.js").catch(() => {});
  }

  window.addEventListener("languageChanged", async (ev) => {
    if (!currentCase || !document.getElementById("result-area")) return;
    const lang = (ev && ev.detail && ev.detail.lang) || getSelectedLanguage();
    try {
      const res = await apiFetch(`/api/cases/${encodeURIComponent(currentCase.tracking_id)}?lang=${encodeURIComponent(lang)}`);
      if (res.ok) {
        const fresh = await res.json();
        renderCase(fresh);
        return;
      }
    } catch {}
    renderCase(currentCase);
  });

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
      const trFn = window.t || ((_, v) => `Subscribed ${v.id} to Timely Alerts.`);
      alert(trFn("common_watched_alert", { id: currentCase.tracking_id }));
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
      const res = await apiFetch("/api/alerts");
      if (res.ok) {
        const d = await res.json();
        badge.textContent = String((d.alerts || []).length);
      }
    } catch {}
  }
  refreshNotifBadge();
  setInterval(refreshNotifBadge, 5000);
});
