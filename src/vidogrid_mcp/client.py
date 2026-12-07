"""Thin async client for the VidoGrid User API (uapi, https://api.vidogrid.ai/uapi/v1).

The MCP server never touches credits or the database. It only forwards the
user's API key to uapi, which does auth, pricing, credit locking and billing.
"""
from __future__ import annotations

import os
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from collections.abc import Awaitable, Callable
from typing import IO, Any

import httpx

from .auth import CREATE_KEY_URL

DEFAULT_BASE_URL = "https://api.vidogrid.ai"


def _user_agent() -> str:
    # UA riêng để lọc được traffic MCP trong log ingress (thay vì "python-httpx/x.y" mặc định).
    try:
        return f"vidogrid-mcp/{version('vidogrid-mcp')}"
    except PackageNotFoundError:
        return "vidogrid-mcp"


USER_AGENT = _user_agent()
TOP_UP_URL = "https://vidogrid.ai/pricing"
RECONNECT_MESSAGE = ("Your VidoGrid sign-in is no longer valid (its API key was deleted or your plan changed). "
                     "Reconnect VidoGrid in your assistant's connector settings and sign in again.")


def _load_dotenv() -> None:
    """Load the repo-root .env (dev convenience). Real environment variables win."""
    path = Path(__file__).resolve().parents[2] / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip())


_load_dotenv()


class VidoGridError(Exception):
    """A user-presentable error from the vidogrid.ai API."""


class VidoGridAuthError(VidoGridError):
    """The API key was refused (missing, deleted or wrong)."""


# uapi never answers 401: a missing key is 400 API_KEY_REQUIRED, an unknown or deleted key 404 API_KEY_NOT_FOUND, and a
# key whose user was deleted 404 USER_NOT_FOUND (vidogrid_common/core/deps.py, get_user_by_api_key).
_AUTH_CODES = ("API_KEY_REQUIRED", "API_KEY_NOT_FOUND", "USER_NOT_FOUND")


def _is_auth_error(resp: httpx.Response) -> bool:
    if resp.status_code == 401:
        return True
    try:
        detail = resp.json().get("detail")
    except ValueError:
        return False
    return isinstance(detail, dict) and detail.get("error_code") in _AUTH_CODES


def _error_message(resp: httpx.Response) -> str:
    code = ""
    message = ""
    try:
        detail = resp.json().get("detail")
        if isinstance(detail, dict):
            code = detail.get("error_code") or ""
            message = detail.get("error_message") or detail.get("message") or ""
        elif isinstance(detail, str):
            message = detail
    except ValueError:
        pass

    if code in _AUTH_CODES or resp.status_code == 401:
        return f"Invalid or missing API key. Create one at {CREATE_KEY_URL} and send it in the x-api-key header."
    if code.endswith("PREMIUM_PLAN_REQUIRED"):
        # uapi uses this for "not on the free trial" as well as Premium-only models (gpt-image-2.5).
        return ("This model is not available on your current plan (the free trial only covers Nano Banana images). "
                "Upgrade at " + TOP_UP_URL)
    if code == "MODEL_UNDER_MAINTENANCE":
        return ("This model is temporarily under maintenance on vidogrid.ai, so it cannot take new jobs right now. "
                "Nothing was charged. Try again later or pick another model from list_models.")
    if code in ("NOT_ENOUGH_CREDIT", "NOT_ENOUGH_AND_LOCK_CREDIT"):
        return f"Not enough credits ({code}). Top up at {TOP_UP_URL}"
    if code in ("MODEL_UNAVAILABLE", "MODEL_BUSY"):
        return ("This model is busy or unavailable on vidogrid.ai right now. Nothing was charged. Try again in a few "
                "minutes or pick another model from list_models.")
    if resp.status_code in (502, 503, 504):
        return "vidogrid.ai is temporarily unavailable (maintenance or outage). Try again later."
    if resp.status_code == 429:
        retry = resp.headers.get("retry-after")
        return "Rate limited by vidogrid.ai. " + (f"Retry in {retry} seconds." if retry else "Wait a moment and try again.")
    text = f"{code}: {message}".strip(": ") or f"HTTP {resp.status_code}"
    return f"vidogrid.ai request failed ({resp.status_code}): {text}"


class VidoGridClient:
    def __init__(self, api_key: str | None = None, base_url: str | None = None,
                 transport: httpx.AsyncBaseTransport | None = None, timeout: float = 60.0,
                 on_auth_error: Callable[[], Awaitable[None]] | None = None):
        # None = stdio/dev mode: read the environment. An explicit key (even empty) never touches the environment.
        self.api_key = api_key if api_key is not None else os.environ.get("VIDOGRID_API_KEY", "")
        self.base_url = (base_url or os.environ.get("VIDOGRID_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self._transport = transport
        self._timeout = timeout
        # Called when uapi refuses the key, e.g. so an OAuth token whose key was deleted gets revoked and the
        # client is sent back through sign-in instead of failing forever.
        self._on_auth_error = on_auth_error

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        if not self.api_key:
            raise VidoGridError(
                f"No API key configured. Create one at {CREATE_KEY_URL} and set VIDOGRID_API_KEY "
                "(stdio) or send it in the x-api-key header (HTTP)."
            )
        # Registry endpoints are relative to /uapi/v1; the few /uapi/v2 routes are given in full.
        if not path.startswith("/uapi/"):
            path = "/uapi/v1" + path
        async with httpx.AsyncClient(
            base_url=self.base_url,
            headers={"x-api-key": self.api_key, "Accept": "application/json", "User-Agent": USER_AGENT},
            transport=self._transport,
            timeout=self._timeout,
        ) as http:
            try:
                resp = await http.request(method, path, **kwargs)
            except httpx.HTTPError as exc:
                raise VidoGridError(f"Could not reach vidogrid.ai: {exc}") from exc
        if resp.status_code >= 400:
            if _is_auth_error(resp):
                if self._on_auth_error is not None:
                    await self._on_auth_error()
                    raise VidoGridAuthError(RECONNECT_MESSAGE)
                raise VidoGridAuthError(_error_message(resp))
            raise VidoGridError(_error_message(resp))
        return resp.json()

    async def account(self) -> dict:
        return await self._request("GET", "/account")

    async def submit(self, endpoint: str, fields: dict[str, Any]) -> dict:
        """POST a generation request (form fields) to any uapi endpoint."""
        return await self._request("POST", endpoint, data=_clean(fields))

    async def get_history(self, uuid: str) -> dict:
        return await self._request("GET", f"/history/{uuid}")

    async def list_histories(self, filter_by: str = "all", page: int = 1, items_per_page: int = 10) -> dict:
        return await self._request(
            "GET", "/histories",
            params={"filter_by": filter_by, "page": page, "items_per_page": items_per_page},
        )

    async def upload(self, filename: str, content: IO[bytes], content_type: str) -> dict:
        """Upload one reference file; uapi stores it and returns a URL the generation endpoints accept."""
        return await self._request("POST", "/uploads", files={"file": (filename, content, content_type)})


def _clean(fields: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in fields.items() if v is not None and v != []}
