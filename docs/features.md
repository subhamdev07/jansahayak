# Jan Sahayak — Feature & Build Tracker

| ID | Category | Feature / Component | Status | Notes |
|---|---|---|---|---|
| S1 | Shared Layer | Explicit Consent Gate & Withdrawal (`consents` table) | [x] | Compulsory before any lookup, routing, or alert |
| S2 | Shared Layer | Distinct Tracking IDs (`VER-` for verification, `CMP-` for complaints) | [x] | Live status lookup via Web & SMS |
| S3 | Shared Layer | Append-Only Audit Log (`audit_logs` table) | [x] | Records actor, transition, timestamp, reason |
| S4 | Shared Layer | Human Review Queue (Approve / Reject with written reason) | [x] | No silent or automated final rejection |
| F1.1 | Feature 1 (Hero) | SQLite `students` & 12 `scholarships` (3 SC/ST, 3 SC/ST/OBC, 3 Exam, 3 Income) | [x] | Built-in rules & document code verification |
| F1.2 | Feature 1 (Hero) | Mock Registry API + Birth, Caste, 10th/12th Board Certificate Codes | [x] | Strict code matching; flags mismatched field |
| F1.3 | Feature 1 (Hero) | Strict Rule-Based Engine (`strict_deterministic_v1`, zero LLM) | [x] | Explicit PASS/FAIL/UNKNOWN trace for income, caste, exam, state, certs |
| F1.4 | Feature 1 (Hero) | Failure Drill (network idempotency, timeout retry, low confidence) | [x] | Network & verification options toggle |
| F2.1 | Feature 2 | SQLite `departments` table for Public Complaint Routing | [x] | Multi-area & PIN/zone support for all public users |
| F2.2 | Feature 2 | Multilingual Complaint Scorer & Clarifying Question / Triage | [x] | Odia, Hindi, Bengali, English; `CMP-` tracking ID |
| F3.1 | Feature 3 | SQLite `watchlists` & `alerts` tables (Students & Public) | [x] | Scholarship deadlines (30/15/7d) + live case status |
| F3.2 | Feature 3 | Strict Rule-Based Alert Job (3/7/15/30d + Missing Doc + Opt-Out) | [x] | Zero LLM; frequency cap and single trusted deadline source |
| UI.1 | Interfaces | Dedicated Multi-Page Portal (`/`, `/scholarships`, `/apply`, `/complaints`, `/track`, `/service-desk`, `/officer`) | [x] | Separate Public Portal, Apply Page, and Officer Dashboard |
| UI.2 | Interfaces | Dynamic Document Form on `/apply` (10th vs 10th+12th, Caste, Competitive Exam) | [x] | Shows only fields required by the chosen scholarship |
| QA.1 | Verification | Automated `pytest` suite & live server on port `5012` | [x] | End-to-end coverage of all 3 features & shared layer |
