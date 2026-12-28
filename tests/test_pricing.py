import httpx
import respx

from vidogrid_mcp import pricing, registry, server
from vidogrid_mcp.pricing import _fetch_table as real_fetch_table

PRICES = "https://api.vidogrid.ai/api/service-prices/all"


def row(name, price, unit="video", **kw):
    return {"model_name": name, "effective_price": price, "price_unit": unit, **kw}


def payload(*rows):
    return {"success": True, "categories": [{"category": "video", "families": [{"family": "x", "models": list(rows)}]}]}


# Shaped like the live list (GET /api/service-prices/all?platform=api|web, 2026-12).
API_ROWS = payload(
    row("grok-imagine-video-1.5", 8.0, resolution="480p", video_duration=6),
    row("grok-imagine-video-1.5", 12.0, resolution="480p", video_duration=10),
    row("grok-imagine-video-1.5-lite", 3.0, resolution="480p", video_duration=6),  # must not leak into 1.5
    row("omni-1.2-flash", 999.0, resolution="720p", video_duration=3),  # uapi's Veo route charges WEB rows
    row("meta-ai-image", 2.0, "image"),
    row("seedance-2-omni_pro", 999.0, resolution="720p", price_unit_ignored=1),
)
WEB_ROWS = payload(
    row("grok-imagine-video-1.5", 999.0, resolution="480p", video_duration=6),  # UAPI rows win when a model has them
    row("veo-3.1-lite", 4.0, service_mode="unstable", resolution="720p"),
    row("veo-3.1-lite", 4.0, service_mode="t2v", resolution="720p"),  # same price twice: shown once
    row("veo-3.1", 100.0, resolution="720p"),  # must not leak into veo-3.1-lite
    row("omni-1.2-flash", 9.0, resolution="720p", video_duration=3),
    row("seedance-2-omni_pro", 20.0, "second", resolution="720p"),
    row("seedance-2-omni_fast", 12.0, "second", resolution="720p"),  # seedance-2.0-fast's row, not seedance-2.0's
    row("nano-banana-2-lite", 3.0, "image", resolution="1K"),
)


def mock_price_list(monkeypatch, api=API_ROWS, web=WEB_ROWS):
    monkeypatch.setattr(pricing, "_fetch_table", real_fetch_table)
    route = respx.get(PRICES)
    route.side_effect = lambda request: httpx.Response(
        200, json=api if request.url.params["platform"] == "api" else web)
    return route


def prices(model, table):
    return pricing.prices_for(registry.get_model(model), table)


@respx.mock
async def test_describe_model_shows_live_prices_and_caches(monkeypatch):
    route = mock_price_list(monkeypatch)
    d = await server.describe_model("grok-imagine-video-1.5")
    assert d["pricing"]["prices"] == [
        {"resolution": "480p", "duration_s": 6, "credits": 8, "per": "video"},
        {"resolution": "480p", "duration_s": 10, "credits": 12, "per": "video"},
    ]
    assert "estimated_credit" in d["pricing"]["exact_cost"]
    await server.describe_model("veo-3.1-lite")
    assert route.call_count == 2  # one request per platform, then served from the cache


@respx.mock
async def test_model_matching_platforms_and_names(monkeypatch):
    mock_price_list(monkeypatch)
    table = await pricing.price_table()
    assert prices("veo-3.1-lite", table) == [{"resolution": "720p", "credits": 4, "per": "video"}]
    # Veo/Omni and Seedance routes look prices up without a platform, so WEB rows apply even when UAPI rows exist.
    assert prices("omni-1.2-flash", table) == [{"resolution": "720p", "duration_s": 3, "credits": 9, "per": "video"}]
    assert prices("seedance-2.0", table) == [{"mode": "pro", "resolution": "720p", "credits": 20, "per": "second"}]
    assert prices("seedance-2.0-fast", table) == [
        {"mode": "fast", "resolution": "720p", "credits": 12, "per": "second"}]
    assert prices("nano-banana-2-lite", table) == [{"resolution": "1K", "credits": 3, "per": "image"}]
    assert prices("muse-ai-image", table) == [{"credits": 2, "per": "image"}]  # priced as meta-ai-image
    assert prices("grok-imagine-video-1.5-lite", table)[0]["credits"] == 3
    assert prices("grok-imagine-video-1.5-extend", table)[0]["credits"] == 8  # same as the model it extends
    assert prices("veo-extend", table) == []


@respx.mock
async def test_price_list_down_still_describes_the_model(monkeypatch):
    monkeypatch.setattr(pricing, "_fetch_table", real_fetch_table)
    respx.get(PRICES).mock(return_value=httpx.Response(503))
    d = await server.describe_model("veo-3.1-lite")
    assert d["pricing"]["prices"] == "Live price list unavailable right now."
    assert d["options"]["resolution"]["choices"] == ["720p", "1080p"]


async def test_model_missing_from_list():
    pricing._cache[pricing._base_url()] = (float("inf"), {"api": {}, "web": {}})
    assert "Not in the public price list" in (await server.describe_model("veo-3.1-lite"))["pricing"]["prices"]
    assert (await server.describe_model("veo-extend"))["pricing"]["prices"] == "Same as the original video's model."
