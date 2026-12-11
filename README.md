# Jan Sahayak — Code Relay 5.0

> **Web2 Track — AI for Bharat · Sub-Track 01: Governance & Public Services**

Jan Sahayak is a multilingual digital governance platform built for last-mile citizens and students. It verifies documents directly against synthetic government registries instead of forcing manual uploads, routes regional-language public complaints to the exact local department by district and PIN code, and delivers rule-based timely alerts with explicit citizen consent and human officer oversight.

---

## Core Architecture & Features

### Shared Governance & Security Layer
- **Explicit Consent & Withdrawal (`consents` table):** Compulsory before registry lookup, complaint routing, OCR fallback, or alert subscriptions; withdrawing consent halts all processing immediately.
- **Role-Based Session Auth (`app/security.py`):** Signed `HttpOnly` cookie sessions (`js_session`), separate Student & Officer portals, and department-scoped Officer queues.
- **5-Minute Sliding Idle Timeout + Silent Tab Monitor:** Student sessions automatically stay active while interacting in the active tab and auto-sign out after 5 minutes of inactivity without a visible countdown timer.
- **Cryptographic Privacy & Zero-Leak Errors:** Salted PBKDF2 passwords, HMAC-SHA256 Aadhaar hashing with server pepper, CSP/CSRF/XSS protections, sliding-window rate limits, and mismatch errors with **Name Match Score (0–100%)** that never leak third-party PII.
- **Distinct Tracking IDs & Append-Only Audit Log:** 12-hex cryptographic `VER-` (verification) and `CMP-` (complaint) tracking IDs, live 5-stage visual roadmap (`/track`), signed Verification & Consent Receipts (`/api/cases/{id}/receipt`), and tamper-evident `audit_logs`.
- **Human Review Queue (`/officer`):** Automated systems never issue final rejections; flagged mismatches, low-confidence complaints, and Forgiving OCR fallbacks route to authenticated officers who must provide written reasons.

### Feature 1 — Certificate & Scholarship Verification (`app/verification.py`, `app/ocr.py`)
- **Direct Registry Verification (`/apply`):** Step-by-step verification against `student_accounts`, `parents`, `birth_certificates`, `caste_certificates`, `class10_certificates` (Roll No + Passing Year), `class12_certificates` (Roll No + Passing Year), and parent-linked `income_certificates` (with expiration check).
- **12 Built-in Scholarships (`/scholarships`):** 3 `SC/ST`, 3 `SC/ST/OBC`, 3 `Exam-Based`, and 3 `Income & Merit` schemes evaluated by a deterministic rule engine (`strict_deterministic_v1`).
- **Re-Verify & Failure Recovery:** Clickable `✓ Verified` buttons with circular loading spinners for database re-verification, plus idempotent retry (`timeout` / `low_confidence`) and Forgiving OCR Fallback (`POST /api/ocr-fallback`).

### Feature 2 — Multilingual Public Complaint Routing (`app/complaints.py`)
- **4 Languages + Code-Mixed Support:** Handles **English, Hindi, Odia, Bengali**, plus Hinglish/code-mixed citizen complaints, voice dictation, and TTS (`Speak Aloud`).
- **Multi-State Sub-Zone Routing (`/complaints`):** Routes across Odisha, West Bengal, and Bihar using state, district, PIN prefix, and Urban vs. Rural disambiguation (e.g., Khordha `751001` Urban WATCO vs. `752055` Rural RWSS), asking clarifying questions when ambiguous.

### Feature 3 — Timely Alerts & Inclusive Access (`app/alerts.py`, `app/jobs.py`)
- **Automated Alerts (`/alerts`):** Background alert & complaint verification jobs track 30/15/7/3-day scholarship deadlines, missing documents, and department complaint progress with frequency caps and opt-out controls.
- **SMS/USSD & CSC Desk (`/service-desk`):** Basic-phone SMS command gateway (`HELP`, `CHECK`, `STATUS`, `RETRY`, `WITHDRAW`) and assisted CSC operator mode.
- **Responsive Multi-Theme UI (`static/styles.css`, `static/common.js`):** Clean **Skin / White / Black** theme switcher designed for both mobile and desktop screens, plus `capacitor.config.json` for Android APK packaging.

---

## Project Structure

```text
api/
  index.py          Single-link Vercel serverless FastAPI entrypoint
app/
  main.py           FastAPI application, middleware, auth & API routes
  db.py             Dual SQLite & Supabase PostgreSQL layer + seed data
  security.py       HMAC session cookies, RBAC, Aadhaar pepper & rate limiting
  verification.py   Strict deterministic rule engine & name match scoring
  complaints.py     Sarvam Clef decision routing, GPS-to-PIN & rule fallback
  ocr.py            Forgiving OCR fallback parser for missing digital records
  alerts.py         Rule-based deadline & status notification dispatcher
  jobs.py           Background complaint & alertness jobs
  translator.py     English, Hindi, Odia, and Bengali message templates
  models.py         Pydantic request & response schemas
static/
  index.html, login.html, schemes.html, apply.html,
  complaints.html, track.html, alerts.html, desk.html, officer.html,
  styles.css, common.js, manifest.json, sw.js
tests/
  test_app.py       End-to-end automated test suite
docs/
  problem.md, ppt.md, features.md, vercel.md
vercel.json         Unified Vercel routing config (frontend + backend)
.env.vercel.example Vercel environment variables template
```

---

## Setup & Run

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure environment (optional for local SQLite; required for Supabase PostgreSQL):**
   Copy `.env.example` to `.env` and fill in your values (never commit `.env`):
   ```bash
   cp .env.example .env
   ```

3. **Run the unified server (Frontend + Backend on port `1256`):**
   ```bash
   python main.py
   ```
   Open **http://127.0.0.1:1256**

4. **Run the test suite:**
   ```bash
   pytest -v
   ```
