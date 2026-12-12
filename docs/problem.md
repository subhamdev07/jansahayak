# Problem Statement — Code Relay 5.0 (IIT Bhubaneswar)

## Track & Sub-Track
- **Track:** Web2 Track — **AI for Bharat** (*Build AI for the last user in the line*)
- **Sub-Track 01:** Governance & Public Services
  - *Grievances in Indian languages routed across departments with live status, or a scholarship and certificate assistant that verifies documents instead of asking for uploads.*

## Who Is "The Last User in the Line"?
- First-generation students, rural families, senior citizens, and daily-wage workers on basic/feature phones, weak 2G/3G networks, low literacy, or regional languages (Odia, Hindi, Bengali), often needing an assisted CSC operator.
- **What they lose today:** ₹200–₹1,000 per application in cyber-café/middleman fees, missed scholarship deadlines, silent rejections from minor spelling mismatches or oversized scans, and complaints lost in department "black holes".

## Mandatory Pillars (4+ Required, #1 Compulsory)
1. **Privacy & Consent (Compulsory):** What data is collected and why, explicit opt-in & withdrawal, role-scoped visibility.
2. **Inclusive Access:** Low literacy, regional languages (Odia, Hindi, Bengali, English), voice/TTS, and CSC assisted mode.
3. **Low-Bandwidth & Offline:** Works on basic phones (SMS/USSD) and weak networks with idempotency keys and retry recovery.
4. **Interoperability:** Verifies records via registry APIs instead of forcing manual document uploads.
5. **Auditability & Human Oversight:** Append-only decision/status log, live user tracking ID, and human officer approval before any final rejection.

## Judging Rubric (100 Points + 10 Prototype Bonus)
- **Pillar depth:** 25 pts
- **Problem & user fit:** 20 pts
- **Exception & failure design (Tie-breaker):** 20 pts (weak network, API timeout, low confidence)
- **Architecture & feasibility:** 15 pts
- **User experience:** 15 pts
- **Clarity:** 5 pts
- **Prototype bonus:** +10 pts (public GitHub repo + README + ≤3-min demo showing 1 complete user journey + 1 failure path)

## Ground Rules
- Free-tier / open-source / local models only; zero paid keys required in Round 1.
- Synthetic, anonymized, or open data only (mask/hash sensitive IDs; never commit API keys).
- **Not accepted:** Generic Q&A chatbots, "chat with your PDF", plain RAG, or simple form-to-web ports.
