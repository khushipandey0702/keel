import os
from datetime import datetime, timezone
from typing import Any

import httpx

from . import config
from .config import DAILY_CALL_LIMIT, SUPABASE_ANON_KEY, SUPABASE_URL
from .errors import AppError


def _service_role_key() -> str:
    # Read from environment at runtime; never hardcode or log secrets.
    return os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()


def db_configured() -> bool:
    return bool(SUPABASE_URL and (SUPABASE_ANON_KEY or _service_role_key()))


def _headers(*, use_service_role: bool = False, prefer: str = "") -> dict[str, str]:
    key = _service_role_key() if use_service_role else SUPABASE_ANON_KEY
    if not key:
        raise AppError("DB_NOT_CONFIGURED", "Database access is not configured on the server.", 503)
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    if prefer:
        headers["Prefer"] = prefer
    return headers


def _base_url() -> str:
    return SUPABASE_URL.rstrip("/")


async def bump_usage(user_id: str, limit: int | None = None) -> None:
    if not (SUPABASE_URL and _service_role_key()):
        if config.REQUIRE_AUTH:
            raise AppError(
                "AUTH_NOT_CONFIGURED",
                "Authentication is required but not configured on the server.",
                503,
            )
        return
    max_calls = DAILY_CALL_LIMIT if limit is None else limit
    payload = {"p_user": user_id, "p_limit": max_calls}
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(
                f"{_base_url()}/rest/v1/rpc/bump_usage",
                headers=_headers(use_service_role=True),
                json=payload,
            )
    except httpx.HTTPError as exc:
        raise AppError("QUOTA_CHECK_FAILED", "Could not verify your daily quota. Please retry.", 503, retry=True) from exc

    if response.status_code >= 400:
        raise AppError("QUOTA_CHECK_FAILED", "Could not verify your daily quota. Please retry.", 503, retry=True)

    try:
        allowed = response.json()
    except ValueError as exc:
        raise AppError("QUOTA_CHECK_FAILED", "Could not verify your daily quota. Please retry.", 503, retry=True) from exc

    if allowed is False:
        raise AppError(
            "QUOTA_EXCEEDED",
            "Free AI calls used up for today. Try again after 00:00 UTC.",
            429,
            retry=False,
        )


async def save_project(
    *,
    user_id: str,
    project_name: str,
    goal: str | None = None,
    profile: dict[str, Any] | None = None,
    cleaning_plan: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    if not (SUPABASE_URL and _service_role_key()):
        return None
    payload = {
        "user_id": user_id,
        "project_name": project_name,
        "goal": goal,
        "profile": profile,
        "cleaning_plan": cleaning_plan,
    }
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(
                f"{_base_url()}/rest/v1/user_projects",
                headers=_headers(use_service_role=True, prefer="return=representation"),
                json=payload,
            )
    except httpx.HTTPError:
        return None
    if response.status_code >= 400:
        return None
    data = response.json()
    if isinstance(data, list) and data:
        row = data[0]
        return row if isinstance(row, dict) else None
    if isinstance(data, dict):
        return data
    return None


async def list_projects(user_id: str, limit: int = 20) -> list[dict[str, Any]]:
    if not (SUPABASE_URL and _service_role_key()):
        return []
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(
                f"{_base_url()}/rest/v1/user_projects",
                headers=_headers(use_service_role=True),
                params={
                    "select": "id,project_name,goal,profile,cleaning_plan,created_at",
                    "user_id": f"eq.{user_id}",
                    "order": "created_at.desc",
                    "limit": str(limit),
                },
            )
    except httpx.HTTPError:
        return []
    if response.status_code >= 400:
        return []
    data = response.json()
    if not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict)]


async def save_contract(*, project_id: str, contract: dict[str, Any]) -> None:
    if not (SUPABASE_URL and _service_role_key()):
        return
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(
                f"{_base_url()}/rest/v1/data_contracts",
                headers=_headers(use_service_role=True),
                json={"project_id": project_id, "contract": contract},
            )
    except httpx.HTTPError:
        return


def utc_day() -> str:
    return datetime.now(timezone.utc).date().isoformat()
