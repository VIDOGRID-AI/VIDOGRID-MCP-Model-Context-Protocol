"""Which models vidogrid.ai offers right now, read from the same public flags the website uses.

Super admins hide models and providers, or put them in maintenance, in admin-frontend. The website reads the result
from `GET /api/v1/model-provider-flags/public` (vidogrid-web stores/model-provider-flags.ts), and so does this server:
a model hidden on the website disappears from list_models and is refused before anything is submitted.

Like the website, this fails open: when the list cannot be read, every registry model counts as available and the
backend has the final word.
"""
from __future__ import annotations

import asyncio
import os
import time
from typing import Any

import httpx

from .client import DEFAULT_BASE_URL, VidoGridError
from .registry import ModelSpec

FLAGS_PATH = "/api/v1/model-provider-flags/public"
CACHE_SECONDS = 300
FAILURE_CACHE_SECONDS = 30
FETCH_TIMEOUT = 5.0

AVAILABLE, HIDDEN, MAINTENANCE = "available", "hidden", "maintenance"

Flags = dict[str, Any]  # {"models": {name: {...}}, "providers": {media_type: {provider: {...}}}}

_cache: dict[str, tuple[float, Flags | None]] = {}
_lock = asyncio.Lock()


def _base_url() -> str:
    return (os.environ.get("VIDOGRID_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")


async def _fetch_flags(base_url: str) -> Flags | None:
    try:
        async with httpx.AsyncClient(base_url=base_url, timeout=FETCH_TIMEOUT,
                                     headers={"Accept": "application/json"}) as http:
            resp = await http.get(FLAGS_PATH)
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, dict) or not isinstance(data.get("models"), dict):
            return None
        return data
    except (httpx.HTTPError, ValueError):
        return None


async def flags() -> Flags | None:
    base_url = _base_url()
    async with _lock:
        hit = _cache.get(base_url)
        if hit and time.monotonic() < hit[0]:
            return hit[1]
        data = await _fetch_flags(base_url)
        _cache[base_url] = (time.monotonic() + (CACHE_SECONDS if data is not None else FAILURE_CACHE_SECONDS), data)
        return data


def status(spec: ModelSpec, data: Flags | None) -> str:
    """available, hidden or maintenance. A model the flags do not list counts as available."""
    if not data:
        return AVAILABLE
    name = spec.flag_name or spec.send_model or spec.id
    model = data.get("models", {}).get(name)
    if not isinstance(model, dict):
        return AVAILABLE
    provider = (data.get("providers", {}).get(model.get("media_type") or "", {}) or {}).get(model.get("provider") or "")
    provider = provider if isinstance(provider, dict) else {}
    if model.get("visible") is False or provider.get("visible") is False:
        return HIDDEN
    if model.get("maintenance") or provider.get("maintenance"):
        return MAINTENANCE
    return AVAILABLE


async def check(spec: ModelSpec) -> None:
    """Refuse a model the website does not offer right now, before any credits are locked."""
    state = status(spec, await flags())
    if state == HIDDEN:
        raise VidoGridError(f"{spec.id} is not offered on vidogrid.ai right now. Call list_models for the models "
                            "you can use.")
    if state == MAINTENANCE:
        raise VidoGridError(f"{spec.id} is temporarily under maintenance on vidogrid.ai, so it cannot take new jobs "
                            "right now. Nothing was charged. Try again later or pick another model from list_models.")
