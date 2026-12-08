import json
import os
from typing import Any

from fastapi import Depends, FastAPI, File, Form, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from freelm import FreeLLM, NoProvidersAvailable, ProviderError

from .agent import run_cleaning_agent
from .auth import auth_configured, get_optional_user
from .cleaning import apply_plan
from .config import AI_PROVIDER_KEY_NAMES, CORS_ORIGINS, MAX_BYTES
from .contract import check_contract, make_contract
from .db import bump_usage, db_configured, list_projects, save_contract, save_project
from .eda import build_eda
from .exporter import build_case_study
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


class ExportIn(BaseModel):
    project_name: str = Field(default="Keel Project", max_length=120)
    goal: str = Field(default="Clean and understand a messy dataset.", max_length=500)
    profile: dict[str, Any] = Field(default_factory=dict)
    plan: dict[str, Any] = Field(default_factory=dict)
    drift: dict[str, Any] | None = None


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "keel-api",
        "auth_configured": auth_configured(),
        "db_configured": db_configured(),
    }


@app.post("/api/echo")
def echo(body: MessageIn) -> dict[str, str | bool]:
    return {"message": body.message, "ok": True}


@app.post("/api/export")
def export_case_study(body: ExportIn) -> dict[str, str]:
    markdown = build_case_study(body.model_dump())
    return {"markdown": markdown}


@app.get("/api/projects")
async def projects_endpoint(user: dict[str, Any] | None = Depends(get_optional_user)) -> dict[str, Any]:
    if not user or not user.get("id"):
        return {"projects": [], "auth_configured": auth_configured(), "db_configured": db_configured()}
    projects = await list_projects(str(user["id"]))
    return {"projects": projects, "auth_configured": auth_configured(), "db_configured": db_configured()}


def _csv_filename(filename: str | None) -> str:
    name = (filename or "").strip()
    if not name.lower().endswith(".csv"):
        raise AppError("BAD_FILE_TYPE", "Please upload a .csv file.")
    return name


async def _read_csv_upload(file: UploadFile) -> Any:
    name = _csv_filename(file.filename)
    raw = await file.read(MAX_BYTES + 1)
    await file.close()
    dataframe = read_csv_safely(raw)
    return name, dataframe


@app.post("/api/profile")
async def profile_endpoint(
    file: UploadFile = File(...),
    project_name: str | None = Form(default=None),
    user: dict[str, Any] | None = Depends(get_optional_user),
) -> dict[str, Any]:
    filename, dataframe = await _read_csv_upload(file)
    if user and user.get("id"):
        await bump_usage(str(user["id"]))
    profile = build_profile(dataframe)
    plan, provider = run_cleaning_agent(profile)
    cleaned, applied, skipped = apply_plan(dataframe, plan["decisions"])
    preview = {
        "before": dataframe.head(10).fillna("").astype(str).to_dict(orient="records"),
        "after": cleaned.head(10).fillna("").astype(str).to_dict(orient="records"),
    }
    saved_project = None
    if user and user.get("id"):
        saved_project = await save_project(
            user_id=str(user["id"]),
            project_name=(project_name or filename.rsplit(".", 1)[0])[:120],
            goal="Profile and clean a CSV dataset",
            profile=profile,
            cleaning_plan=plan,
        )
    return {
        "profile": profile,
        "plan": plan,
        "applied": applied,
        "skipped": skipped,
        "preview": preview,
        "provider": provider,
        "project": saved_project,
    }


@app.post("/api/chat")
async def chat(
    body: MessageIn,
    user: dict[str, Any] | None = Depends(get_optional_user),
) -> dict[str, Any]:
    if not any(os.getenv(name) for name in AI_PROVIDER_KEY_NAMES):
        raise AppError(
            "AI_NOT_CONFIGURED",
            "Add a provider API key to apps/api/.env before asking Keel.",
            503,
        )
    if user and user.get("id"):
        await bump_usage(str(user["id"]))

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



@app.post("/api/eda")
async def eda_endpoint(
    file: UploadFile = File(...),
    _user: dict[str, Any] | None = Depends(get_optional_user),
) -> dict[str, Any]:
    _, dataframe = await _read_csv_upload(file)
    result = build_eda(dataframe)
    return result

@app.post("/api/contract")
async def contract_endpoint(
    file: UploadFile = File(...),
    project_id: str | None = Form(default=None),
    user: dict[str, Any] | None = Depends(get_optional_user),
) -> dict[str, Any]:
    filename, dataframe = await _read_csv_upload(file)
    contract = make_contract(dataframe)
    if user and project_id:
        await save_contract(project_id=project_id, contract=contract)
    return {
        "filename": filename,
        "contract": contract,
        "profile": {
            "rows_profiled": int(len(dataframe)),
            "columns": len(dataframe.columns),
            "duplicate_rows": int(dataframe.duplicated().sum()),
        },
    }


@app.post("/api/contract/check")
async def contract_check_endpoint(
    file: UploadFile = File(...),
    contract: str = Form(...),
    _user: dict[str, Any] | None = Depends(get_optional_user),
) -> dict[str, Any]:
    filename, dataframe = await _read_csv_upload(file)
    try:
        contract_payload = json.loads(contract)
    except json.JSONDecodeError as exc:
        raise AppError(
            "BAD_CONTRACT",
            "The contract data is not valid JSON.",
        ) from exc

    result = check_contract(contract_payload, dataframe)
    return {
        "filename": filename,
        "contract": contract_payload if isinstance(contract_payload, dict) else {"columns": {}},
        "result": result,
    }
