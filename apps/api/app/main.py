import os
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

load_dotenv()

app = FastAPI(title="Keel API", version="0.1.0")

origins = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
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


@app.post("/api/chat")
def chat(body: MessageIn) -> dict[str, Any]:
    if not any(
        os.getenv(name)
        for name in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY")
    ):
        raise HTTPException(
            status_code=503,
            detail="Add GEMINI_API_KEY to apps/api/.env and restart the API.",
        )

    try:
        from freelm import FreeLLM
    except ImportError as exc:
        raise HTTPException(status_code=503, detail="freelm is not installed.") from exc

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
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return {
        "text": response.text,
        "provider": getattr(response, "provider", None),
        "model": getattr(response, "model", None),
    }
