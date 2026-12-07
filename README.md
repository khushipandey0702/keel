# Keel

A senior data mentor for students. This repo is the Week 1 wire: a Next.js UI on your machine and a FastAPI service that answers a health check.

## Run it

API (terminal 1):

```powershell
cd apps/api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --port 8000
```

Web (terminal 2):

```powershell
cd apps/web
npm install
npm run dev
```

Open http://localhost:3000 and click **Check API**. The page calls `GET /health` on the API.

Copy `apps/api/.env.example` to `apps/api/.env` and add `GEMINI_API_KEY` when you want **Ask Keel** to reach a model. Without a key, the health check still works.

## Layout

- `apps/web` — Next.js UI
- `apps/api` — FastAPI (`/health`, `/api/echo`, `/api/chat`)
