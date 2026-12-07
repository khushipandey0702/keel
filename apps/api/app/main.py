import os
from typing import Any

from fastapi import FastAPI, File, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from freelm import FreeLLM, NoProvidersAvailable, ProviderError

from .agent import run_cleaning_agent
from .cleaning import apply_plan
from .config import AI_PROVIDER_KEY_NAMES, CORS_ORIGINS, MAX_BYTES
from .errors import AppError, install_handlers
from .profile import build_profile, read_csv_safely

app = FastAPI(title="Keel API", version="0.1.0")
install_handlers(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class MessageIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "keel-api"}


@app.post("/api/echo")
def echo(body: MessageIn) -> dict[str, str | bool]:
    return {"message": body.message, "ok": True}


@app.post("/api/profile")
def profile_endpoint(file: UploadFile = File(...)) -> dict[str, Any]:
    if not (file.filename or "").lower().endswith(".csv"):
        raise AppError("BAD_FILE_TYPE", "Please upload a .csv file.")

    raw = file.file.read(MAX_BYTES + 1)
    # TODO Week 4: verify the Supabase user and enforce the daily model-call quota.
    dataframe = read_csv_safely(raw)
    profile = build_profile(dataframe)
    plan, provider = run_cleaning_agent(profile)
    cleaned, applied, skipped = apply_plan(dataframe, plan["decisions"])
    preview = {
        "before": dataframe.head(10).fillna("").astype(str).to_dict(orient="records"),
        "after": cleaned.head(10).fillna("").astype(str).to_dict(orient="records"),
    }
    return {
        "profile": profile,
        "plan": plan,
        "applied": applied,
        "skipped": skipped,
        "preview": preview,
        "provider": provider,
    }


@app.post("/api/chat")
def chat(body: MessageIn) -> dict[str, Any]:
    if not any(os.getenv(name) for name in AI_PROVIDER_KEY_NAMES):
        raise AppError(
            "AI_NOT_CONFIGURED",
            "Add a provider API key to apps/api/.env before asking Keel.",
            503,
        )

    try:
        llm = FreeLLM.from_env(strategy="priority")
        response = llm.chat(
            [
                {
                    "role": "system",
                    "content": (
                        "You are Keel, a senior data mentor for students. "
                        "Answer in plain language, in under 120 words."
                    ),
                },
                {"role": "user", "content": body.message},
            ],
            model="chat:fast",
        )
    except (NoProvidersAvailable, ProviderError) as exc:
        raise AppError(
            "AI_UNAVAILABLE",
            "The free AI models are busy. Try again shortly.",
            503,
            retry=True,
        ) from exc
    except Exception as exc:
        raise AppError(
            "AI_UNAVAILABLE",
            "Keel could not reach an AI provider. Check the provider setup and try again.",
            503,
            retry=True,
        ) from exc

    return {
        "text": response.text,
        "provider": getattr(response, "provider", None),
        "model": getattr(response, "model", None),
    }
