from typing import Any

import httpx
from fastapi import Header

from . import config
from .config import SUPABASE_ANON_KEY, SUPABASE_SERVICE_ROLE_KEY, SUPABASE_URL
from .errors import AppError


def auth_configured() -> bool:
    return bool(SUPABASE_URL and SUPABASE_ANON_KEY)


def auth_ready() -> bool:
    return bool(SUPABASE_URL and SUPABASE_ANON_KEY and SUPABASE_SERVICE_ROLE_KEY)


async def get_optional_user(authorization: str | None = Header(default=None)) -> dict[str, Any] | None:
    """Return the Supabase user when configured; allow anonymous local mode when not.

    This keeps local development working before Supabase is configured, while
    enforcing auth once SUPABASE_URL/SUPABASE_ANON_KEY are set.
    When REQUIRE_AUTH is true, missing config fails closed (503).
    """
    if not auth_configured():
        if config.REQUIRE_AUTH:
            raise AppError(
                "AUTH_NOT_CONFIGURED",
                "Authentication is required but not configured on the server.",
                503,
            )
        return None
    if config.REQUIRE_AUTH and not auth_ready():
        raise AppError(
            "AUTH_NOT_CONFIGURED",
            "Authentication is required but not configured on the server.",
            503,
        )

    if not authorization or not authorization.startswith("Bearer "):
        raise AppError("AUTH_MISSING", "Please sign in first.", 401)

    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise AppError("AUTH_MISSING", "Please sign in first.", 401)

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(
                f"{SUPABASE_URL.rstrip('/')}/auth/v1/user",
                headers={
                    "Authorization": f"Bearer {token}",
                    "apikey": SUPABASE_ANON_KEY,
                },
            )
    except httpx.HTTPError as exc:
        raise AppError(
            "AUTH_UNAVAILABLE",
            "Could not reach the sign-in service. Please try again.",
            503,
            retry=True,
        ) from exc

    if response.status_code != 200:
        raise AppError("AUTH_INVALID", "Your session expired. Please sign in again.", 401)

    data = response.json()
    if not isinstance(data, dict) or not data.get("id"):
        raise AppError("AUTH_INVALID", "Your session is invalid. Please sign in again.", 401)
    return data
