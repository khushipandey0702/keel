# Keel

A senior data mentor for students. This repo is the Week 1 wire: a Next.js UI on your machine and a FastAPI service that answers a health check.

## Run it

API (terminal 1):

```powershell
cd apps/api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
copy .env.example .env
uvicorn app.main:app --reload --port 8000
```

The API also accepts CSV uploads at `POST /api/profile`. The route profiles a file
of up to 8 MB and 5,000 rows, asks the configured free model for a cleaning plan,
applies only the safe cleaning actions, and returns a 10-row before/after preview.
Authentication and daily quotas are not implemented yet.

Run the API tests from `apps/api` with `pytest -q`. They use a fake model provider
and do not make external model calls.

Web (terminal 2):

```powershell
cd apps/web
npm install
npm run dev
```

Open http://localhost:3000 and click **Check API**. The page calls `GET /health` on the API.

Copy `apps/api/.env.example` to `apps/api/.env` and add `GEMINI_API_KEY` when you want **Ask Keel** to reach a model. Without a key, the health check still works.

To make one manual provider check without exposing the key, run
`python scripts/check_ai.py` from `apps/api`. It makes one short model call and
prints only the reply and provider name. Do not run this during automated tests.

## Layout

- `apps/web` — Next.js UI
- `apps/api` — FastAPI (`/health`, `/api/echo`, `/api/chat`, `/api/profile`)
