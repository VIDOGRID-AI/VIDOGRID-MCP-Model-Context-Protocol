import re

import httpx
import pytest
import respx

from vidogrid_mcp import registry, server
from vidogrid_mcp.client import VidoGridClient, VidoGridError

BASE = "https://api.vidogrid.ai/uapi/v1"


@pytest.fixture(autouse=True)
def client(monkeypatch):
    monkeypatch.setattr(server, "_client", VidoGridClient(api_key="k", base_url="https://api.vidogrid.ai"))


def build(model, prompt="a fox in the snow, cinematic", options=None, **kw):
    return registry.build_request(registry.get_model(model), prompt, options, **kw)


def test_every_spec_is_internally_consistent():
    for m in registry.all_models():
        assert m.kind in registry.KINDS and m.endpoint.startswith("/")
        for name, p in m.params.items():
            if p.default is not None and p.choices is not None:
                assert p.default in p.choices, (m.id, name)
        assert m.price_platform in (None, "web", "api"), m.id
        m.describe()  # must not raise


def test_model_counts_and_families():
    models = registry.all_models()
    assert len([m for m in models if m.kind == "image"]) == 7
    assert len([m for m in models if m.kind == "video"]) == 11
    assert len([m for m in models if m.kind == "extend"]) == 3
    assert {m.family for m in models} == {"nano-banana", "grok", "gpt-image", "vela", "muse", "veo", "seedance"}


def test_hidden_and_legacy_models_are_not_offered():
    # Kling, Minimax and Flux are hidden provider tabs on VidoGrid; storyboard and the old names are not public.
    for model in ("kling-video-3-0", "minimax-h3", "flux-3", "grok-storyboard", "grok-3", "grok-lower",
                  "nano-banana-2", "sd-2-lower", "omni-flash", "gpt-image-2", "veo-2", "seedance-2-omni"):
        with pytest.raises(VidoGridError, match="Unknown model"):
            registry.get_model(model)


def test_nano_banana_request():
    ep, f = build("nano-banana-2.1", options={"resolution": "2K", "output_format": "jpeg"},
                  image_urls=["u1"], history_uuids=["h1"])
    assert ep == "/generate_image" and f["model"] == "nano-banana-2.1"
    assert f["resolution"] == "2K" and f["output_format"] == "jpeg"
    # The backend reads previous generations from `ref_histories`; `ref_history` would be dropped silently.
    assert f["file_urls"] == ["u1"] and f["ref_histories"] == ["h1"] and "ref_history" not in f
    with pytest.raises(VidoGridError, match="at most 5"):
        build("nano-banana-pro", image_urls=[f"u{i}" for i in range(6)])
    with pytest.raises(VidoGridError, match="style"):
        build("nano-banana-pro", options={"style": "Anime General"})  # SnapGen-only option


def test_unknown_option_lists_allowed():
    with pytest.raises(VidoGridError, match="Allowed options"):
        build("nano-banana-pro", options={"bogus": 1})


def test_grok_image_caps_and_history_only():
    ep, f = build("grok-image", options={"num_result": 5, "orientation": "vertical"}, history_uuids=["h"])
    assert ep == "/imagen/grok" and "model" not in f and f["num_result"] == 5 and f["ref_history"] == ["h"]
    with pytest.raises(VidoGridError, match="between 1 and 5"):
        build("grok-image", options={"num_result": 6})
    with pytest.raises(VidoGridError, match="does not support reference images"):
        build("grok-image", image_urls=["u"])


def test_gpt_image_25():
    ep, f = build("gpt-image-2.5", options={"aspect_ratio": "21:9"}, history_uuids=["h"])
    assert ep == "/imagen/gpt-image-2.5" and "model" not in f and f["ref_history"] == ["h"]
    assert registry.get_model("gpt-image-2.5").premium
    with pytest.raises(VidoGridError, match="Allowed options"):
        build("gpt-image-2.5", options={"mode": "high"})


def test_vela_image_takes_one_reference_of_either_kind():
    ep, f = build("vela-ai-image", options={"resolution": "720p"}, image_urls=["u"])
    assert ep == "/imagen/vela" and f["file_url"] == ["u"]
    with pytest.raises(VidoGridError, match="either"):
        build("vela-ai-image", image_urls=["u"], history_uuids=["h"])
    with pytest.raises(VidoGridError, match="at most 1"):
        build("vela-ai-image", image_urls=["u1", "u2"])


def test_muse_image_endpoint_and_price_name():
    ep, f = build("muse-ai-image", options={"orientation": "square"}, history_uuids=["h"])
    assert ep == "/imagen/muse" and f["ref_history"] == ["h"]
    assert registry.get_model("muse-ai-image").price_name == "meta-ai-image"
    _, f = build("muse-ai-image", image_urls=["u1", "u2"], history_uuids=["h"])
    assert f["file_urls"] == ["u1", "u2"] and f["ref_history"] == ["h"]
    with pytest.raises(VidoGridError):
        build("muse-ai-image", image_urls=[f"u{i}" for i in range(10)], history_uuids=["h"])


def test_veo_request():
    ep, f = build("veo-3.1-fast", options={"duration": 4, "resolution": "1080p"}, image_urls=["https://x/a.png"])
    assert ep == "/video-gen/veo"
    assert f["model"] == "veo-3.1-fast" and f["duration"] == 4 and f["ref_images"] == ["https://x/a.png"]
    with pytest.raises(VidoGridError, match="duration"):
        build("veo-3.1", options={"duration": 10})
    with pytest.raises(VidoGridError, match="does not support reference videos"):
        build("veo-3.1", video_urls=["v"])


def test_omni_models():
    _, f = build("omni-1.2-flash", options={"duration": 15, "mode_image": "ingredient"}, video_urls=["v"])
    assert f["model"] == "omni-1.2-flash" and f["duration"] == 15 and f["ref_videos"] == ["v"]
    with pytest.raises(VidoGridError, match="between 3 and 15"):
        build("omni-1.2-flash", options={"duration": 16})
    assert build("omni-1.1-flash", options={"duration": 10})[1]["duration"] == 10
    with pytest.raises(VidoGridError, match="mode_image"):
        build("omni-1.1-flash", options={"mode_image": "frame"})  # Omni 1.1 is ingredient only


def test_wrong_kind_points_to_right_tool():
    with pytest.raises(VidoGridError, match="generate_video"):
        registry.get_model("veo-3.1", "image")
    with pytest.raises(VidoGridError, match="extend_video"):
        registry.get_model("veo-extend", "video")
    with pytest.raises(VidoGridError, match="Unknown model"):
        registry.get_model("nope")


def test_grok_video_refs_and_durations():
    ep, f = build("grok-imagine-video-1.5", options={"duration": 7}, image_urls=["u1", "u2"])
    assert ep == "/video-gen/grok-imagine-video-1.5" and "model" not in f and f["file_urls"] == ["u1", "u2"]
    with pytest.raises(VidoGridError, match="at most 5"):
        build("grok-imagine-video-1.5", image_urls=[f"u{i}" for i in range(6)])
    with pytest.raises(VidoGridError, match="either"):
        build("grok-imagine-video-1.5", image_urls=["u"], history_uuids=["h"])
    _, f = build("grok-imagine-video-1.5", history_uuids=["img-uuid"])
    assert f["ref_images"] == ["img-uuid"]
    with pytest.raises(VidoGridError, match="duration"):
        build("grok-imagine-video-1.5", options={"duration": 12})
    with pytest.raises(VidoGridError, match="duration"):
        build("grok-imagine-video-1.5-lite", options={"duration": 8})
    with pytest.raises(VidoGridError, match="at most 1"):
        build("grok-imagine-video-1.5-lite", image_urls=["u1", "u2"])
    with pytest.raises(VidoGridError, match="aspect_ratio"):
        build("grok-imagine-video-1.5", options={"aspect_ratio": "16:9"})  # backend rejects ratios here


def test_bool_and_int_coercion():
    _, f = build("grok-imagine-video-1.5-lite", options={"skip_audio": "true", "duration": "10"})
    assert f["skip_audio"] is True and f["duration"] == 10


def test_seedance_always_sends_mode_and_duration():
    # The backend's own defaults (mode=fast, duration=4) are invalid for sd-2 / sd-2.5.
    _, f = build("sd-2")
    assert f["model"] == "sd-2" and f["mode"] == "lower" and f["duration"] == 5
    assert build("sd-2.5", options={"duration": 30})[1]["duration"] == 30
    with pytest.raises(VidoGridError, match="duration"):
        build("sd-2", options={"duration": 30})
    with pytest.raises(VidoGridError, match="does not support reference videos"):
        build("sd-2", video_urls=["v"])
    with pytest.raises(VidoGridError, match="at most 4"):
        build("sd-2.5", image_urls=["i"] * 5)


def test_vela_and_muse_video():
    ep, f = build("vela-ai-video", image_urls=[f"u{i}" for i in range(11)], history_uuids=["h"])
    assert ep == "/video-gen/vela" and f["model"] == "vela-ai-video" and len(f["file_urls"]) == 11
    with pytest.raises(VidoGridError, match="at most 12"):
        build("vela-ai-video", image_urls=[f"u{i}" for i in range(13)])
    ep, f = build("muse-ai-video", image_urls=["u"])
    assert ep == "/video-gen/muse" and f["model"] == "muse-ai-video"
    with pytest.raises(VidoGridError, match="duration"):
        build("muse-ai-video", options={"duration": 5})


def test_registry_ships_no_price_numbers():
    # Numbers come from the live price list (pricing.py); a hard-coded one goes stale silently.
    for m in registry.all_models():
        assert not re.search(r"\d+\s*credits?", m.pricing), (m.id, m.pricing)


def test_routes_without_platform_are_priced_from_web_rows():
    for model in ("nano-banana-pro", "veo-3.1", "omni-1.2-flash", "veo-extend", "sd-2"):
        assert registry.get_model(model).price_platform == "web", model
    for model in ("grok-image", "grok-imagine-video-1.5", "vela-ai-video", "muse-ai-video"):
        assert registry.get_model(model).price_platform is None, model


async def test_list_and_describe_tools():
    out = await server.list_models(kind="video", family="veo")
    assert out["count"] == 5 and all(m["family"] == "veo" for m in out["models"])
    out = await server.list_models(kind="extend")
    assert {m["id"] for m in out["models"]} == {
        "veo-extend", "grok-imagine-video-1.5-extend", "grok-imagine-video-1.5-lite-extend"}
    d = await server.describe_model("omni-1.2-flash")
    assert d["options"]["duration"]["range"] == [3, 15]


@respx.mock
async def test_generate_video_sends_form_to_right_endpoint():
    route = respx.post(f"{BASE}/video-gen/seedance").mock(return_value=httpx.Response(
        200, json={"uuid": "u1", "model_name": "sd-2", "estimated_credit": 6}))
    out = await server.generate_video("a dog surfing", model="sd-2", options={"duration": 5})
    body = route.calls[0].request.content.decode()
    assert "model=sd-2" in body and "duration=5" in body and "mode=lower" in body
    assert out["uuid"] == "u1" and out["estimated_credit"] == 6


@respx.mock
async def test_extend_video():
    route = respx.post(f"{BASE}/video-extend/veo").mock(return_value=httpx.Response(200, json={"uuid": "u2"}))
    await server.extend_video("veo-extend", "vid-uuid", "the camera pans up")
    assert "ref_history=vid-uuid" in route.calls[0].request.content.decode()

    route = respx.post(f"{BASE}/video-extend/grok-imagine-video-1.5-lite").mock(
        return_value=httpx.Response(200, json={"uuid": "u3"}))
    await server.extend_video("grok-imagine-video-1.5-lite-extend", "vid-2", "she turns around",
                              options={"duration": 10})
    body = route.calls[0].request.content.decode()
    assert "ref_history=vid-2" in body and "duration=10" in body


@respx.mock
async def test_premium_required_message():
    respx.post(f"{BASE}/imagen/muse").mock(return_value=httpx.Response(
        403, json={"detail": {"error_code": "PREMIUM_PLAN_REQUIRED"}}))
    with pytest.raises(VidoGridError, match="not available on your current plan"):
        await server.generate_image("a cat", model="muse-ai-image")


@respx.mock
async def test_model_under_maintenance_is_explained():
    respx.post(f"{BASE}/imagen/vela").mock(return_value=httpx.Response(
        400, json={"detail": {"error_code": "MODEL_UNDER_MAINTENANCE", "error_message": "under maintenance"}}))
    with pytest.raises(VidoGridError, match="temporarily under maintenance"):
        await server.generate_image("a cat", model="vela-ai-image")


@respx.mock
async def test_model_busy_is_explained():
    respx.post(f"{BASE}/video-gen/veo").mock(return_value=httpx.Response(
        503, json={"detail": {"error_code": "MODEL_BUSY", "error_message": "busy"}}))
    with pytest.raises(VidoGridError, match="busy or unavailable"):
        await server.generate_video("a lake at dawn", model="veo-3.1")
