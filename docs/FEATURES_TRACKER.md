# Jan Sahayak — Feature & Build Tracker

| ID | Category | Feature / Component | Status | Notes |
|---|---|---|---|---|
| S1 | Shared Layer | Explicit Consent Gate & Withdrawal (`consents` table) | [x] | Compulsory before any lookup, routing, or alert |
| S2 | Shared Layer | Distinct Tracking IDs (`VER-` for verification, `CMP-` for complaints) | [x] | Live status lookup via Web & SMS |
| S3 | Shared Layer | Append-Only Audit Log (`audit_logs` table) | [x] | Records actor, transition, timestamp, reason |
| S4 | Shared Layer | Human Review Queue (Approve / Reject with written reason) | [x] | No silent or automated final rejection |
| F1.1 | Feature 1 (Hero) | SQLite `students` & `scholarships` tables with JSON eligibility rules | [x] | Multiple students & multiple scholarships |
| F1.2 | Feature 1 (Hero) | Mock Registry API (match, mismatch, timeout) + masked IDs | [x] | Field-by-field comparison & confidence score |
| F1.3 | Feature 1 (Hero) | Deterministic Rule Engine (`eligible`, `almost_eligible`, `not_eligible`) | [x] | Plain-language reason per scholarship |
| F1.4 | Feature 1 (Hero) | Failure Drill (network idempotency, timeout retry, low confidence) | [x] | Demo-ready toggles |
| F2.1 | Feature 2 | SQLite `departments` table for Public Complaint Routing | [x] | Multi-area & PIN/zone support for all public users |
| F2.2 | Feature 2 | Multilingual Complaint Scorer & Clarifying Question / Triage | [x] | Odia, Hindi, Bengali, English; `CMP-` tracking ID |
| F3.1 | Feature 3 | SQLite `watchlists` & `alerts` tables (Students & Public) | [x] | Scholarship deadlines (30/15/7d) + live case status |
| F3.2 | Feature 3 | Scheduled Morning Alert Job + Frequency Cap + One-Tap Opt-Out | [x] | Single trusted deadline source, SMS/voice channel |
| UI.1 | Interfaces | Lightweight Web UI + Odia/Hindi/Bengali/English + Voice TTS | [x] | Mobile-first, Speak Aloud, CSC Assisted Mode, SMS Simulator |
| QA.1 | Verification | Automated `pytest` suite & live server on port `5012` | [x] | End-to-end coverage of all 3 features & shared layer |
