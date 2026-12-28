import httpx
import pytest
import respx

from vidogrid_mcp import availability, registry, server
from vidogrid_mcp.availability import _fetch_flags as real_fetch_flags
from vidogrid_mcp.client import VidoGridError

FLAGS = "https://api.vidogrid.ai/api/v1/model-provider-flags/public"


def model(provider, media="video", visible=True, maintenance=False):
    return {"media_type": media, "provider": provider, "visible": visible, "maintenance": maintenance}


# Shaped like the live response (2026-12).
LIVE = {
    "models": {
        "veo-3.1-lite": model("veo"),
        "omni-1.2-flash": model("veo", maintenance=True),
        "kling-video-3-0": model("kling", visible=False),
        "grok-imagine-video-1.5": model("grok"),
        "muse-ai-image": model("muse", media="image"),
    },
    "providers": {
        "video": {"veo": {"visible": True, "maintenance": False}, "grok": {"visible": True, "maintenance": False}},
        "image": {"muse": {"visible": False, "maintenance": False}},
    },
}


def mock_flags(monkeypatch, payload=LIVE, status=200):
    monkeypatch.setattr(availability, "_fetch_flags", real_fetch_flags)
    return respx.get(FLAGS).mock(return_value=httpx.Response(status, json=payload))


def state(model_id, data=LIVE):
    return availability.status(registry.get_model(model_id), data)


def test_status_reads_model_and_provider_flags():
    assert state("veo-3.1-lite") == availability.AVAILABLE
    assert state("kling-video-3-0") == availability.HIDDEN
    assert state("omni-1.2-flash") == availability.MAINTENANCE
    assert state("muse-ai-image") == availability.HIDDEN  # provider hidden hides its models
    assert state("nano-banana-2.1") == availability.AVAILABLE  # not listed: fail open
    assert state("kling-video-3-0", None) == availability.AVAILABLE  # flags unreadable: fail open


def test_extend_follows_the_model_it_continues():
    hidden = {"models": {"grok-imagine-video-1.5": model("grok", visible=False)}, "providers": {}}
    assert state("grok-imagine-video-1.5-extend", hidden) == availability.HIDDEN


@respx.mock
async def test_list_models_hides_and_marks_maintenance(monkeypatch):
    route = mock_flags(monkeypatch)
    ids = {m["id"]: m for m in (await server.list_models())["models"]}
    assert "kling-video-3-0" not in ids and "muse-ai-image" not in ids
    assert ids["omni-1.2-flash"]["maintenance"] is True
    assert "maintenance" not in ids["veo-3.1-lite"]
    await server.list_models(kind="video")
    assert route.call_count == 1  # cached


@respx.mock
async def test_generate_refuses_hidden_and_maintenance_before_submitting(monkeypatch):
    mock_flags(monkeypatch)
    submit = respx.post(url__startswith="https://api.vidogrid.ai/uapi/")
    with pytest.raises(VidoGridError, match="not offered"):
        await server.generate_video("a cat", model="kling-video-3-0")
    with pytest.raises(VidoGridError, match="maintenance"):
        await server.generate_video("a cat", model="omni-1.2-flash")
    assert not submit.called


@respx.mock
async def test_flags_down_fails_open(monkeypatch):
    mock_flags(monkeypatch, status=503)
    ids = [m["id"] for m in (await server.list_models())["models"]]
    assert len(ids) == len(registry.all_models())
    assert (await server.describe_model("veo-3.1-lite"))["availability"] == availability.AVAILABLE


def test_new_models_follow_their_website_flag():
    data = {"providers": {}, "models": {name: model("x", visible=False) for name in (
        "seedance-2-6-plus", "seedance-2-6-flash-plus", "happywan", "happywan-prime", "kling-video-4-5-preview",
        "muse-2")}}
    for model_id in ("seedance-2.6", "seedance-2.6-flash", "happywan", "happywan-prime", "kling-video-4-5-preview",
                     "kling-video-4-5-draft-upgrade", "muse-2"):
        assert state(model_id, data) == availability.HIDDEN, model_id
