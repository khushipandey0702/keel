# Keel

Messy data in. A pipeline you can explain out.

Keel is a browser-based data mentor for students. It profiles a CSV, proposes safe cleaning actions, shows a before/after preview, generates quick EDA charts, checks schema drift against a contract, and exports a case-study markdown report.

## What is implemented

- **Week 1 (wire):** Next.js UI + FastAPI health/echo/chat endpoints.
- **Week 2 (profiler/cleaner):** safe CSV parsing (size/row/encoding guards), deterministic profile, AI cleaning plan (one call + one repair), whitelist-only cleaning actions, before/after preview, structured API errors.
- **Week 3 (EDA + drift):** deterministic Auto-EDA charts/insights (`/api/eda`) and schema contract + drift check (`/api/contract`, `/api/contract/check`) with UI.
- **Week 4 (hardening/start of production flow):**
  - Optional Supabase auth integration in web (sign in/up/out) when configured.
  - Optional backend auth verification via Supabase JWT when Supabase is configured.
  - Optional daily quota enforcement (`bump_usage` RPC) when Supabase service role is configured.
  - Optional project save/list endpoints (`/api/projects`) when DB is configured.
  - Case-study Markdown export (`/api/export`) + UI download button.
  - CI workflow for API tests/compile and web lint/build.

> Note: Auth/DB/quota features are **configuration-gated**. Local mode still works without Supabase so the project is runnable for development and demos.

## Repo layout

- `apps/web` - Next.js (App Router) UI
- `apps/api` - FastAPI backend
- `supabase/schema.sql` - Supabase tables/RLS/quota function starter

## Run locally (Windows PowerShell)

### 1) API

```powershell
cd apps/api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --port 8000
```

API: `http://localhost:8000` (docs at `/docs`)

### 2) Web

```powershell
cd apps/web
npm install
Copy-Item .env.example .env.local
npm run dev
```

Web: `http://localhost:3000`

## Environment variables (do not commit secrets)

### API (`apps/api/.env`)
- `GEMINI_API_KEY` / `GROQ_API_KEY` / `OPENROUTER_API_KEY` (at least one for AI features)
- `CORS_ORIGINS` (comma-separated)
- `SUPABASE_URL` (optional, enables auth verification)
- `SUPABASE_ANON_KEY` (optional, enables auth verification)
- `SUPABASE_SERVICE_ROLE_KEY` (optional, enables DB save/quota RPC; server-only)
- `DAILY_CALL_LIMIT` (default 15)
- `REQUIRE_AUTH` (`false` for local dev; set `true` in hosted environments to require Supabase auth/config and fail closed when missing)

### Web (`apps/web/.env.local`)
- `NEXT_PUBLIC_API_URL` (e.g. `http://localhost:8000`)
- `NEXT_PUBLIC_SUPABASE_URL` (optional)
- `NEXT_PUBLIC_SUPABASE_ANON_KEY` (optional)

## API endpoints (current)

- `GET /health`
- `POST /api/echo`
- `POST /api/chat`
- `POST /api/profile` (CSV upload -> profile + AI plan + cleaned preview)
- `POST /api/eda` (CSV upload -> deterministic charts/insights)
- `POST /api/contract` (CSV upload -> schema contract)
- `POST /api/contract/check` (CSV + contract JSON -> drift report)
- `POST /api/export` (profile/plan/drift -> markdown case study)
- `GET /api/projects` (saved projects for signed-in user; requires DB config)

## Safety / reliability rules (from docs)

- Python computes facts; model explains (no raw CSV sent to model).
- Model output is validated and only whitelisted cleaning actions are applied.
- Upload limits: CSV only, 8 MB max, 5,000 rows profiled.
- Structured error responses: `{ "error": { "code", "message", "retry" } }`.
- No secrets in git. Never expose service-role keys to the browser.

## Tests

API tests (no real model calls):

```powershell
cd apps/api
.\.venv\Scripts\python.exe -m pytest -q
```

Web lint/build:

```powershell
cd apps/web
npm run lint
npm run build
```

## Supabase setup (optional but recommended for Week 4)

1. Create a Supabase project.
2. Run `supabase/schema.sql` in the SQL editor.
3. Set API/web env vars (see above).
4. Configure Auth redirect URLs for local/dev and deployed frontend.
5. If enabling quota persistence, provide `SUPABASE_SERVICE_ROLE_KEY` to the API only.

## Deployment (free-tier friendly)

- **API (Render):** root `apps/api`, build `pip install -r requirements.txt`, start `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- **Web (Vercel):** root `apps/web`, set `NEXT_PUBLIC_API_URL` to Render URL
- Set CORS origins to your deployed web URL + localhost.
