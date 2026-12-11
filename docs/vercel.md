# Vercel Deployment Guide (Single-Link Setup)

Jan Sahayak deploys as **one unified Vercel app** (`api/index.py` + `vercel.json`) serving both the **Frontend** (`/`, `/schemes`, `/apply`, `/complaints`, `/track`, `/login`, `/desk`, `/officer`) and **Backend** (`/api/*`) from a single URL.

## 1. Environment Variables (Vercel Dashboard)
Add the keys from `.env.vercel.example` under **Project Settings -> Environment Variables** (Production & Preview):
- `SUPABASE_DB_URL`: Use the **IPv4 Pooler** connection string (`pooler.supabase.com:6543`) from Supabase Dashboard -> Connect, because Vercel Serverless does not reach direct IPv6 `db.*.supabase.co:5432`.
- `SARVAM_API_KEY` & `SARVAM_DECISION_MODEL=clef`
- `JAN_SAHAYAK_SESSION_SECRET`, `AADHAAR_PEPPER`, `JAN_SAHAYAK_OFFICER_PASSWORD`

*(If `SUPABASE_DB_URL` is unreachable or omitted, `app/db.py` automatically falls back to `/tmp/jan_sahayak.db` on Vercel.)*

## 2. Deploy Options
- **GitHub Import**: Connect `subhamdev07/jansahayak` on `vercel.com/new` (Framework Preset: **Other**; Root Directory: `.`).
- **Vercel CLI**:
  ```powershell
  npm run deploy:vercel
  ```
