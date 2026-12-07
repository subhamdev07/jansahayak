# HaqSetu — Voice/SMS & Assisted Scholarship & Certificate Eligibility Desk

> **Code Relay 5.0 (IIT Bhubaneswar) — Web2 Track: "AI for Bharat"**  
> **Sub-track 01:** Governance & Public Services

HaqSetu helps "the last user in the line" (first-generation students and families on basic phones, weak networks, or regional languages) verify scholarship and certificate eligibility **via structured APIs instead of manual document uploads**, with explicit consent, plain-language Odia/Hindi/English explanations, and human-in-the-loop oversight.

---

## Pillar Mapping (5 Pillars Addressed)

| Pillar | Where in User Journey | Why the Solution Fails Without It |
|---|---|---|
| **01. Privacy & Consent (Compulsory)** | Before any registry lookup (`POST /api/cases`) and via one-click/SMS withdrawal (`/consent/withdraw`) | Unconsented data pulls break citizen trust and violate data-protection principles |
| **02. Inclusive Access** | Citizen Desk, plain-language English/Hindi/Odia translator (`app/translator.py`), and CSC Assisted Mode | English/jargon-heavy web forms lock out regional speakers and low-literacy users |
| **03. Low-Bandwidth & Offline** | Basic-phone SMS/USSD gateway (`POST /api/sms`), lightweight static UI, and `idempotency_key` deduplication | Flaky rural connections cause timeouts and duplicate/lost applications |
| **04. Interoperability** | Automated verification against synthetic Academic, Income, and Caste/Domicile registries (`app/registries.py`) | Forcing manual scans/uploads recreates the exact cyber-café bottleneck and rejection loops |
| **05. Auditability & Human Oversight** | Append-only `audit_logs` table (`app/db.py`) and Officer Review Queue (`POST /api/cases/{id}/review`) | Silent AI rejections leave citizens without recourse on high-stakes entitlements |

---

## Quickstart (Zero Paid Keys / 100% Synthetic Data)

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000` in your browser.

### Run Automated Tests

```bash
pytest -v
```

---

## 3-Minute Demo Script (Happy Path + Failure Path)

1. **Happy Path (Citizen Desk or SMS/USSD):**
   - Select **Odia (`ଓଡ଼ିଆ`)** or **English** and click `STU-1001 (Eligible)`.
   - Keep **Compulsory Privacy & Consent** checked and click **Verify via Registry APIs**.
   - Show `COMPLETED` status, plain-language message (zero upload required), and the append-only audit log.
2. **Failure & Recovery Path (Tie-Breaker):**
   - Switch **Demo Failure Simulator** to **API Timeout (`VERIFICATION_PENDING`)** and submit.
   - Show that the system does **not** crash or falsely reject—it saves the Tracking ID safely.
   - Click **Simulate Network Drop & Retry** to show `Idempotent Replay` (no duplicate created), then click **Retry Pending Verification** to recover to `COMPLETED`.
3. **Human-in-the-Loop:**
   - Submit `STU-1002 (Sita Devi Panda)` -> routes to `HUMAN_REVIEW` (`NAME_INITIAL_PARTIAL_MATCH`), then approve from the **Officer Review** tab.
