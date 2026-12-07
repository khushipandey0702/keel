import json
import os
import re
from typing import Any, Literal

from freelm import FreeLLM, NoProvidersAvailable, ProviderError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .config import AI_PROVIDER_KEY_NAMES
from .errors import AppError

ALLOWED_ACTIONS = (
    "fillna_median",
    "fillna_mode",
    "cast_numeric",
    "drop_duplicates",
    "drop_column",
)

SYSTEM_PROMPT = """You are a senior data engineer mentoring a student.
You receive a JSON profile computed from their CSV. Never invent columns or statistics.
Return ONLY a JSON object:
{"observation": "...cite column names and null_pct from the profile...",
 "decisions": [{"column": "Age", "action": "fillna_median", "why": "...", "risk": "..."}],
 "code": "commented pandas, one line per decision",
 "risks": ["what this cleaning can distort"],
 "student_explanation": "plain language, second person, under 160 words"}
Allowed actions: fillna_median, fillna_mode, cast_numeric, drop_duplicates, drop_column.
Never impute identifier columns. Say so in risks."""


class CleaningDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    column: str = Field(min_length=1)
    action: Literal[
        "fillna_median",
        "fillna_mode",
        "cast_numeric",
        "drop_duplicates",
        "drop_column",
    ]
    why: str
    risk: str


class CleaningPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    observation: str
    decisions: list[CleaningDecision]
    code: str
    risks: list[str]
    student_explanation: str


def parse_json(text: str) -> dict[str, Any]:
    if not isinstance(text, str):
        invalid_text = str(text)
        raise json.JSONDecodeError("Expected text containing a JSON object", invalid_text, 0)
    content = text.strip()
    if content.startswith("```"):
        match = re.fullmatch(
            r"```(?:json)?\s*(.*?)\s*```",
            content,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if match is None:
            raise json.JSONDecodeError("Invalid JSON code fence", content, 0)
        content = match.group(1).strip()

    result = json.loads(content)
    if not isinstance(result, dict):
        raise json.JSONDecodeError("Expected a JSON object", content, 0)
    return result


def _validate_plan(value: dict[str, Any]) -> dict[str, Any]:
    try:
        return CleaningPlan.model_validate(value, strict=True).model_dump()
    except ValidationError as exc:
        raise AppError(
            "AI_INVALID_PLAN",
            "The model returned an invalid plan or an action outside the allowed cleaning list.",
            502,
        ) from exc


def _chat(llm: Any, messages: list[dict[str, str]]) -> Any:
    try:
        return llm.chat(messages, model="chat:fast")
    except (NoProvidersAvailable, ProviderError) as exc:
        raise AppError(
            "AI_UNAVAILABLE",
            "The free AI models are busy. Try again shortly.",
            503,
            retry=True,
        ) from exc


def run_cleaning_agent(
    profile: dict[str, Any], llm: Any | None = None
) -> tuple[dict[str, Any], str | None]:
    try:
        if llm is not None:
            client = llm
        else:
            if not any(os.getenv(name) for name in AI_PROVIDER_KEY_NAMES):
                raise AppError(
                    "AI_NOT_CONFIGURED",
                    "Add a provider API key to apps/api/.env before requesting a profile.",
                    503,
                )
            client = FreeLLM.from_env(strategy="priority")
    except AppError:
        raise
    except (NoProvidersAvailable, ProviderError) as exc:
        raise AppError(
            "AI_UNAVAILABLE",
            "The free AI models are busy. Try again shortly.",
            503,
            retry=True,
        ) from exc

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps(profile)},
    ]

    response = _chat(client, messages)
    try:
        parsed = parse_json(response.text)
    except (json.JSONDecodeError, TypeError):
        repair_messages = [
            *messages,
            {"role": "assistant", "content": str(response.text)},
            {
                "role": "user",
                "content": (
                    "Your previous response was not valid JSON. Return only one JSON object "
                    "matching the requested schema and allowed actions."
                ),
            },
        ]
        response = _chat(client, repair_messages)
        try:
            parsed = parse_json(response.text)
        except (json.JSONDecodeError, TypeError) as exc:
            raise AppError(
                "AI_INVALID_RESPONSE",
                "The model returned invalid JSON after one repair attempt.",
                502,
            ) from exc

    return _validate_plan(parsed), getattr(response, "provider", None)