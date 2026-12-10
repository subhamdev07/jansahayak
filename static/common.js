const OFFLINE_KEY = "jan_sahayak_offline_v4";
const OFFLINE_IDB_NAME = "jan_sahayak_offline_db";
const OFFLINE_IDB_STORE = "queue";
const API_BASE_KEY = "jan_sahayak_api_base";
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

function getApiBase() {
  const saved = (localStorage.getItem(API_BASE_KEY) || "").trim().replace(/\/+$/, "");
  if (saved) return saved;
  if (window.Capacitor && typeof window.Capacitor.isNativePlatform === "function" && window.Capacitor.isNativePlatform()) {
    return "http://10.0.2.2:5012";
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
  if (!navigator.onLine) {
    if (isQueueableEndpoint(endpoint)) {
      await enqueueOfflineItem(endpoint, payload);
      alert("You appear offline. Saved in local IndexedDB and will auto-sync & clear when online.");
    } else {
      alert("You appear offline. Connect to the internet to run this check.");
    }
    return null;
  }
  try {
    const res = await fetch(apiUrl(endpoint), {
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
    if (isQueueableEndpoint(endpoint)) {
      await enqueueOfflineItem(endpoint, payload);
      alert("Network dropped. Saved in local IndexedDB and will auto-sync & clear automatically.");
    } else {
      alert("Network error. Please retry.");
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
      const res = await fetch(apiUrl(item.endpoint), {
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
        const res = await fetch(apiUrl(item.endpoint), {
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
      const urg = data.details.urgent ? "Urgent" : "Normal";
      const sev = data.details.severity ? ` &middot; <strong>Severity:</strong> ${escapeHtml(data.details.severity)}` : "";
      const src = data.details.decision_source ? ` &middot; <strong>Engine:</strong> ${escapeHtml(data.details.decision_source)}` : "";
      extra.innerHTML = `<p><strong>Assigned Department:</strong> ${escapeHtml(data.details.department_name)} &middot; <strong>Helpline:</strong> ${escapeHtml(data.details.helpline)} &middot; <strong>SLA:</strong> ${escapeHtml(data.details.sla_hours)}h &middot; <strong>Priority:</strong> ${escapeHtml(urg)}${sev}${src}</p>`;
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

const UI_TRANSLATIONS = {
  en: {
    hero_eyebrow: "Digital Governance · Portal",
    hero_title: "Choose your service portal",
    hero_desc: "Clean, direct access to verified scholarships, public grievances, and live tracking — built for both mobile and desktop.",
    card_student_title: "Student Portal",
    card_student_desc: "Sign in with your 14-digit Unique ID or register with Aadhaar to verify records and apply for 12 scholarships.",
    card_student_btn: "Student Login / Register →",
    card_public_title: "Public Grievances",
    card_public_desc: "Submit local complaints in Indian languages and track automatic department routing in real time.",
    card_public_btn: "File Complaint →",
    card_track_btn: "Track Status",
    card_officer_title: "Officer Console",
    card_officer_desc: "Review flagged scholarship mismatches and oversee public complaint escalations with audit logs.",
    card_officer_btn: "Open Officer Portal →",
    nav_home: "Home",
    nav_schemes: "Schemes",
    nav_complaints: "Complain",
    nav_track: "Track",
  },
  hi: {
    hero_eyebrow: "डिजिटल गवर्नेंस · पोर्टल",
    hero_title: "अपना सेवा पोर्टल चुनें",
    hero_desc: "सत्यापित छात्रवृत्ति, जन शिकायत निवारण और लाइव ट्रैकिंग — मोबाइल और डेस्कटॉप दोनों के लिए।",
    card_student_title: "छात्र पोर्टल",
    card_student_desc: "14-अंकीय यूनिक आईडी से लॉगिन करें या आधार से पंजीकरण करके 12 छात्रवृत्तियों के लिए आवेदन करें।",
    card_student_btn: "छात्र लॉगिन / पंजीकरण →",
    card_public_title: "जन शिकायत",
    card_public_desc: "अपनी भाषा में शिकायत दर्ज करें और सही स्थानीय विभाग की लाइव ट्रैकिंग देखें।",
    card_public_btn: "शिकायत दर्ज करें →",
    card_track_btn: "स्थिति देखें",
    card_officer_title: "अधिकारी कंसोल",
    card_officer_desc: "दस्तावेज़ मिलान और शिकायत निवारण की मानवीय समीक्षा व ऑडिट लॉग देखें।",
    card_officer_btn: "अधिकारी पोर्टल खोलें →",
    nav_home: "होम",
    nav_schemes: "छात्रवृत्ति",
    nav_complaints: "शिकायत",
    nav_track: "ट्रैक",
  },
  or: {
    hero_eyebrow: "ଡିଜିଟାଲ୍ ଶାସନ · ପୋର୍ଟାଲ୍",
    hero_title: "ଆପଣଙ୍କ ସେବା ପୋର୍ଟାଲ୍ ବାଛନ୍ତୁ",
    hero_desc: "ଯାଞ୍ଚ ହୋଇଥିବା ଛାତ୍ରବୃତ୍ତି, ଜନ ଅଭିଯୋଗ ଏବଂ ଲାଇଭ୍ ଟ୍ରାକିଂ — ମୋବାଇଲ୍ ଓ ଡେସ୍କଟପ୍ ପାଇଁ।",
    card_student_title: "ଛାତ୍ର ପୋର୍ଟାଲ୍",
    card_student_desc: "୧୪-ଅଙ୍କ ବିଶିଷ୍ଟ ଆଇଡିରେ ଲଗଇନ୍ କରନ୍ତୁ କିମ୍ବା ଆଧାରରେ ପଞ୍ଜିକରଣ କରି ୧୨ଟି ଛାତ୍ରବୃତ୍ତି ପାଇଁ ଆବେଦନ କରନ୍ତୁ।",
    card_student_btn: "ଛାତ୍ର ଲଗଇନ୍ / ପଞ୍ଜିକରଣ →",
    card_public_title: "ଜନ ଅଭିଯୋଗ",
    card_public_desc: "ଆପଣଙ୍କ ଭାଷାରେ ଅଭିଯୋଗ ଦାଖଲ କରନ୍ତୁ ଏବଂ ସଠିକ୍ ବିଭାଗର ଲାଇଭ୍ ସ୍ଥିତି ଦେଖନ୍ତୁ।",
    card_public_btn: "ଅଭିଯୋଗ ଦାଖଲ କରନ୍ତୁ →",
    card_track_btn: "ସ୍ଥିତି ଦେଖନ୍ତୁ",
    card_officer_title: "ଅଧିକାରୀ କନସୋଲ୍",
    card_officer_desc: "ଚିହ୍ନିତ ତ୍ରୁଟି ଏବଂ ଅଭିଯୋଗ ସମାଧାନର ସମୀକ୍ଷା ଓ ଅଡିଟ୍ ଲଗ୍ ଦେଖନ୍ତୁ।",
    card_officer_btn: "ଅଧିକାରୀ ପୋର୍ଟାଲ୍ →",
    nav_home: "ହୋମ୍",
    nav_schemes: "ବୃତ୍ତି",
    nav_complaints: "ଅଭିଯୋଗ",
    nav_track: "ଟ୍ରାକ୍",
  },
  bn: {
    hero_eyebrow: "ডিজিটাল গভর্ন্যান্স · পোর্টাল",
    hero_title: "আপনার সেবা পোর্টাল বেছে নিন",
    hero_desc: "যাচাইকৃত বৃত্তি, জন-অভিযোগ এবং লাইভ ট্র্যাকিং — মোবাইল ও ডেস্কটপ উভয়ের জন্য।",
    card_student_title: "ছাত্র পোর্টাল",
    card_student_desc: "১৪-সংখ্যার ইউনিক আইডি দিয়ে লগইন করুন বা আধার দিয়ে নিবন্ধন করে ১২টি বৃত্তিতে আবেদন করুন।",
    card_student_btn: "ছাত্র লগইন / নিবন্ধন →",
    card_public_title: "জন-অভিযোগ",
    card_public_desc: "আপনার ভাষায় অভিযোগ জমা দিন এবং সঠিক দপ্তরের লাইভ অবস্থা দেখুন।",
    card_public_btn: "অভিযোগ করুন →",
    card_track_btn: "অবস্থা দেখুন",
    card_officer_title: "অফিসার কনসোল",
    card_officer_desc: "চিহ্নিত নথির অমিল ও অভিযোগ নিষ্পত্তির মানবিক পর্যালোচনা ও অডিট লগ দেখুন।",
    card_officer_btn: "অফিসার পোর্টাল →",
    nav_home: "হোম",
    nav_schemes: "বৃত্তি",
    nav_complaints: "অভিযোগ",
    nav_track: "ট্র্যাক",
  },
};

function applyUiTranslations(lang) {
  const dict = UI_TRANSLATIONS[lang] || UI_TRANSLATIONS.en;
  document.documentElement.lang = lang || "en";
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const key = el.getAttribute("data-i18n");
    if (dict[key]) el.textContent = dict[key];
  });
}

function mountMobileNav() {
  const path = window.location.pathname;
  if (path.startsWith("/officer") || document.querySelector(".mobile-nav")) return;
  const nav = document.createElement("nav");
  nav.className = "mobile-nav";
  nav.setAttribute("aria-label", "Mobile navigation");
  const links = [
    { href: "/", key: "nav_home", match: (p) => p === "/" },
    { href: "/schemes", key: "nav_schemes", match: (p) => p.startsWith("/schemes") || p.startsWith("/scholarships") || p.startsWith("/apply") },
    { href: "/complaints", key: "nav_complaints", match: (p) => p.startsWith("/complaints") },
    { href: "/track", key: "nav_track", match: (p) => p.startsWith("/track") },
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
    applyUiTranslations(langSel.value);
    langSel.addEventListener("change", () => {
      localStorage.setItem(LANG_KEY, langSel.value);
      applyUiTranslations(langSel.value);
    });
  } else {
    applyUiTranslations(localStorage.getItem(LANG_KEY) || "en");
  }

  autoSyncOfflineQueue();
  window.addEventListener("online", autoSyncOfflineQueue);
  if ("serviceWorker" in navigator && !(window.Capacitor && window.Capacitor.isNativePlatform && window.Capacitor.isNativePlatform())) {
    navigator.serviceWorker.register("/static/sw.js").catch(() => {});
  }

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
