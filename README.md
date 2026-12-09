# Jan Sahayak — Code Relay 5.0 (Team SOLENOID)

> **Web2 Track — AI for Bharat · Sub-Track 01: Governance & Public Services**

Jan Sahayak is built around **3 core features** on top of **1 shared layer**, backed by a multi-table SQLite database (`students`, `scholarships`, `departments`, `cases`, `consents`, `audit_logs`, `watchlists`, `alerts`).

## Architecture
- **Shared Layer:** Explicit consent & withdrawal (`consents`), distinct Tracking IDs (`VER-XXXXXX` for verifications, `CMP-XXXXXX` for public complaints), append-only `audit_logs`, and a Human Review Queue (rejections require a written reason).
- **Feature 1 — Certificate & Scholarship Verification (`app/verification.py`):** API-first registry lookup (masked IDs) + deterministic JSON rule engine evaluating multiple scholarships (`eligible`, `almost_eligible`, `not_eligible`).
- **Feature 2 — Public Complaint Routing (`app/complaints.py`):** Open to all public users; shortlists local departments from SQLite (`departments`) by state/district/PIN/area and scores the multilingual complaint.
- **Feature 3 — Timely Alerts (`app/alerts.py`):** Watchlist + morning alert job for both students (30/15/7-day scholarship deadlines) and public citizens (tracking ID updates) with frequency cap and one-tap opt-out.

## Docs & Feature Tracker
- [Problem Statement](docs/PROBLEM_STATEMENT.md)
- [PPT Summary](docs/PPT_SUMMARY.md)
- [Features Tracker](docs/FEATURES_TRACKER.md)

## Run & Test
```bash
pip install -r requirements.txt
python -m uvicorn app.main:app --port 5012
pytest -v
```
