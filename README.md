# Jan Sahayak — Vernacular Governance & Grievance Assistant

> **Code Relay 5.0 (IIT Bhubaneswar) — Web2 Track: "AI for Bharat"**  
> **Team:** `SOLENOID` · **Sub-track 01:** Governance & Public Services

Jan Sahayak serves "the last user in the line" (first-generation students, rural families, and basic-phone users) by:
1. **Verifying scholarship & certificate eligibility via synthetic registry APIs instead of forcing document uploads** (with Forgiving OCR + client-side compression only as a fallback).
2. **Routing regional-language grievances (English, Hindi, Odia, Bengali) across exact district/state departments** via a 2-stage classifier + CSV lookup table (`data/departments.csv`).

---

## Pillar Mapping (5 Pillars Addressed)

| Pillar | Where in User Journey | Why the Solution Fails Without It |
|---|---|---|
| **01. Privacy & Consent (Compulsory)** | Before any registry lookup or grievance routing (`POST /api/cases`, `POST /api/grievances`) and via one-click/SMS withdrawal (`/consent/withdraw`) | Unconsented data pulls break citizen trust and violate data-protection principles |
| **02. Inclusive Access** | 4-language plain-language engine (English, Hindi, Odia, Bengali), **Speak Aloud** TTS (`speechSynthesis`), and CSC Assisted Mode | English/jargon-heavy portals lock out regional speakers and low-literacy users |
| **03. Low-Bandwidth & Offline** | Basic-phone SMS/USSD gateway (`POST /api/sms`), local offline queue (`localStorage` + `Sync Now`), and `idempotency_key` deduplication | Flaky rural connections cause timeouts and duplicate/lost applications |
| **04. Interoperability** | Automated checks against synthetic Academic, Income, and Caste/Domicile registries (`app/registries.py`) + CSV regional department mapping (`data/departments.csv`) | Forcing manual scans/uploads recreates cyber-café bottlenecks and wrong-department black holes |
| **05. Auditability & Human Oversight** | Append-only `audit_logs` table (`app/db.py`) and Officer Review Queue (`POST /api/cases/{id}/review`) | Silent AI rejections or misrouted complaints leave citizens without recourse |

---

## Quickstart (Zero Paid Keys / 100% Synthetic Data)

```bash
pip install -r requirements.txt
python -m uvicorn app.main:app --port 5012
```

Open `http://127.0.0.1:5012` in your browser.

### Run Automated Tests

```bash
pytest -v
```

### Build Android APK (Capacitor)

```bash
npm install
npx cap add android
npx cap sync android
npx cap open android
```

---

## 3-Minute Demo Script (Happy Path + Failure Path)

1. **Happy Path (API-First Verification + Voice Output):**
   - Select **Odia (`ଓଡ଼ିଆ`)** and click `STU-1001 · Ramesh (Cuttack)`.
   - Click **Verify via Registry APIs** -> shows `COMPLETED` with zero uploads, plus **Speak Aloud** and the append-only audit log.
2. **Regional Grievance Routing (`Grievance Desk` tab):**
   - Click `Water · Khordha (Hindi)` -> routes to **WATCO (Bhubaneswar Circle)**; switch district to `Cuttack` -> routes to **PHEO (Cuttack)**.
3. **Failure & Offline Recovery (Tie-Breaker):**
   - Toggle **Offline Mode** in the top bar and submit a request -> queued locally in `localStorage`. Uncheck and click **Sync Now** to sync and clear local storage.
   - Or select **API Timeout (`VERIFICATION_PENDING`)** -> click **Simulate Network Drop & Retry** (`Idempotent Replay`) -> click **Retry Pending Verification** to recover to `COMPLETED`.
