# PPT Summary — Jan Sahayak (Team SOLENOID)

- **Project Title:** Jan Sahayak — Vernacular Governance & Grievance Assistant
- **Team Name:** `SOLENOID` (Lead: Subham Moharana, Member 1: Sri Saswat Das)
- **Track:** Web2 Track — 01. Governance & Public Services

## Core Solution Pillars from PPT
1. **Problem:** Over 70% of non-English-speaking citizens rely on middlemen or cyber-cafés, losing ₹200–₹1,000 per application and missing deadlines due to English-only portals, upload loops, and unrouted grievances.
2. **Product Idea (Jan Sahayak):**
   - **Regional Chatbot & Voice:** Odia, Hindi, Bengali, and English text + Voice TTS speaker mode.
   - **API-First Document & Scholarship Verification:** Verifies records via registry APIs instead of asking for uploads, tolerating minor spelling mismatches and flagging only the wrong field for human review.
   - **Public Department Routing:** Collects regional complaints from any citizen and routes them to the right local department with live tracking.
   - **Timely Alerts:** Proactive 30/15/7-day deadline and live case-status alerts via SMS or voice.
3. **Tech Stack:**
   - **Backend & DB:** Python (FastAPI) + SQLite (local) / PostgreSQL (Supabase) with multi-table design (`students`, `scholarships`, `departments`, `cases`, `consents`, `audit_logs`, `watchlists`, `alerts`).
   - **Frontend & Mobile:** Ultra-lightweight HTML5/CSS3/JS Web App + Capacitor Android 10+ APK parity + SMS/USSD fallback.
   - **AI & Rules:** Deterministic JSON rule engine for eligibility/routing decisions; regional language layer & Web Speech API TTS for plain-language communication.
