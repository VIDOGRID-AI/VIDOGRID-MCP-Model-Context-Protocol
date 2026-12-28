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
    assert len([m for m in models if m.kind == "image"]) == 10
    assert len([m for m in models if m.kind == "video"]) == 29
    assert len([m for m in models if m.kind == "extend"]) == 6
    assert {m.family for m in models} == {"nano-banana", "grok", "gpt-image", "vela", "muse", "veo", "seedance",
                                          "kling", "happywan", "flux", "minimax"}


def test_retired_unusable_and_legacy_models_are_not_offered():
    # sd-2 / sd-2.5 are retired; lipsync has no audio input on uapi; storyboard, free-* and internal ids are not public.
    for model in ("sd-2", "sd-2.5", "kling-video-lipsync", "grok-storyboard", "free-image", "free-video",
                  "seedance-2-omni", "seedance-2-plus", "seedance-2.5-edit", "nano-banana-2", "omni-flash"):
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
        build("nano-banana-2.1", image_urls=[f"u{i}" for i in range(6)])
    with pytest.raises(VidoGridError, match="style"):
        build("nano-banana-2.1", options={"style": "Anime General"})  # SnapGen-only option


def test_unknown_option_lists_allowed():
    with pytest.raises(VidoGridError, match="Allowed options"):
        build("nano-banana-2.1", options={"bogus": 1})


def test_grok_image_uses_v2_with_history_refs():
    ep, f = build("grok-image", options={"num_result": 6, "orientation": "vertical", "resolution": "2k"},
                  history_uuids=["h1", "h2"])
    assert ep == "/uapi/v2/imagen/grok" and "model" not in f and f["num_result"] == 6 and f["resolution"] == "2k"
    assert f["ref_images"] == ["h1", "h2"]
    with pytest.raises(VidoGridError, match="between 1 and 6"):
        build("grok-image", options={"num_result": 7})
    with pytest.raises(VidoGridError, match="does not support reference images"):
        build("grok-image", image_urls=["u"])


def test_gpt_image_2_and_26():
    ep, f = build("gpt-image-2", options={"mode": "high", "resolution": "4K"}, history_uuids=["h"])
    assert ep == "/imagen/gpt-image-2" and f["mode"] == "high" and f["ref_history"] == ["h"]
    assert registry.get_model("gpt-image-2").price_platform == "web"
    for m in ("gpt-image-2.6-flare", "gpt-image-2.6-sunburst"):
        ep, f = build(m, options={"mode": "max", "resolution": "12K"})
        assert ep == f"/imagen/{m}" and f["mode"] == "max"
        spec = registry.get_model(m)
        assert not spec.premium and spec.price_platform == "api"
    with pytest.raises(VidoGridError, match="mode"):
        build("gpt-image-2", options={"mode": "max"})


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
    ep, f = build("veo-3.1-lite", options={"duration": 4, "resolution": "1080p"}, image_urls=["https://x/a.png"])
    assert ep == "/video-gen/veo"
    assert f["model"] == "veo-3.1-lite" and f["duration"] == 4 and f["ref_images"] == ["https://x/a.png"]
    with pytest.raises(VidoGridError, match="duration"):
        build("veo-3.1-lite", options={"duration": 10})
    with pytest.raises(VidoGridError, match="does not support reference videos"):
        build("veo-3.1-lite", video_urls=["v"])


def test_wrong_kind_points_to_right_tool():
    with pytest.raises(VidoGridError, match="generate_video"):
        registry.get_model("veo-3.1-lite", "image")
    with pytest.raises(VidoGridError, match="extend_video"):
        registry.get_model("veo-extend", "video")
    with pytest.raises(VidoGridError, match="Unknown model"):
        registry.get_model("nope")


def test_grok_video_v2_frames_and_ingredients():
    # Frame mode (the default): 1-2 images go to first_frame / last_frame, as URLs or generated-image uuids.
    ep, f = build("grok-imagine-video-1.5", options={"duration": 7}, image_urls=["u1", "u2"])
    assert ep == "/uapi/v2/video-gen/grok-imagine-video-1.5" and "model" not in f
    assert f["image_mode"] == "frame" and f["first_frame"] == "u1" and f["last_frame"] == "u2" and "file_urls" not in f
    _, f = build("grok-imagine-video-1.5", history_uuids=["img-uuid"])
    assert f["first_frame"] == "img-uuid"
    with pytest.raises(VidoGridError, match="ingredient"):
        build("grok-imagine-video-1.5", image_urls=["u1", "u2", "u3"])
    # Ingredient mode: URLs (file_urls) or generated-image uuids (ref_images), not both.
    _, f = build("grok-imagine-video-1.5", options={"image_mode": "ingredient"}, image_urls=["u1", "u2", "u3"])
    assert f["file_urls"] == ["u1", "u2", "u3"] and "first_frame" not in f
    with pytest.raises(VidoGridError, match="at most 5"):
        build("grok-imagine-video-1.5", options={"image_mode": "ingredient"}, image_urls=[f"u{i}" for i in range(6)])
    with pytest.raises(VidoGridError, match="either"):
        build("grok-imagine-video-1.5", options={"image_mode": "ingredient"}, image_urls=["u"], history_uuids=["h"])
    with pytest.raises(VidoGridError, match="duration"):
        build("grok-imagine-video-1.5", options={"duration": 12})
    with pytest.raises(VidoGridError, match="aspect_ratio"):
        build("grok-imagine-video-1.5", options={"aspect_ratio": "16:9"})  # backend rejects ratios here
    # Lite stays on v1.
    ep, _ = build("grok-imagine-video-1.5-lite", image_urls=["u"])
    assert ep == "/video-gen/grok-imagine-video-1.5-lite"
    with pytest.raises(VidoGridError, match="duration"):
        build("grok-imagine-video-1.5-lite", options={"duration": 8})
    with pytest.raises(VidoGridError, match="at most 1"):
        build("grok-imagine-video-1.5-lite", image_urls=["u1", "u2"])


def test_bool_and_int_coercion():
    _, f = build("grok-imagine-video-1.5-lite", options={"skip_audio": "true", "duration": "10"})
    assert f["skip_audio"] is True and f["duration"] == 10


def test_seedance_v2_omni_and_frames():
    ep, f = build("seedance-2.0", image_urls=["i1", "i2"], video_urls=["v"], audio_urls=["a"])
    assert ep == "/video-gen/seedance-v2" and f["model"] == "seedance-2.0" and f["mode"] == "omni"
    assert f["reference_images"] == ["i1", "i2"] and f["reference_videos"] == ["v"] and f["reference_audios"] == ["a"]
    _, f = build("seedance-2.0-fast", options={"mode": "frames"}, image_urls=["start", "end"])
    assert f["start_frame"] == "start" and f["last_frame"] == "end" and "reference_images" not in f
    with pytest.raises(VidoGridError, match="frames mode"):
        build("seedance-2.0", options={"mode": "frames"}, image_urls=["a"], video_urls=["v"])
    with pytest.raises(VidoGridError, match="URLs"):
        build("seedance-2.0", options={"mode": "frames"}, history_uuids=["h"])
    # Models without a mode must not send one; draft must send 480p (the backend default 720p is invalid).
    _, f = build("seedance-2.5-draft")
    assert "mode" not in f and f["resolution"] == "480p"
    with pytest.raises(VidoGridError, match="Allowed options"):
        build("seedance-2.0-mini", options={"mode": "omni"})
    with pytest.raises(VidoGridError, match="between 4 and 15"):
        build("seedance-2.0", options={"duration": 20})
    assert build("seedance-2.5-omni", options={"duration": 30, "speed": "svip"})[1]["speed"] == "svip"
    with pytest.raises(VidoGridError, match="at most 4000"):
        build("seedance-2.0", prompt="x" * 4001)
    assert build("seedance-2.5-omni", prompt="x" * 15000)  # 4000 is the 2.0 limit only
    with pytest.raises(VidoGridError, match="at most 12 references"):
        build("seedance-2.0", image_urls=["i"] * 9, video_urls=["v"] * 3, audio_urls=["a"])


def test_seedance_draft_upgrade_needs_no_prompt():
    ep, f = build("seedance-2.5-draft-upgrade", prompt="", options={"resolution": "4k"}, history_uuids=["d1"])
    assert ep == "/video-gen/seedance/upgrade-draft" and f == {"resolution": "4k", "ref_history": ["d1"]}


def test_kling_models():
    ep, f = build("kling-video-4-0", options={"duration": 30, "mode_image": "ingredient"}, image_urls=["i"] * 10,
                  video_urls=["v1", "v2"])
    assert ep == "/video-gen/kling" and f["model"] == "kling-video-4-0" and f["mode"] == "720p"
    assert len(f["ref_images"]) == 10 and f["ref_videos"] == ["v1", "v2"]
    assert build("kling-video-3-0")[1]["mode"] == "standard_720"  # plain mode values misroute 3.0
    with pytest.raises(VidoGridError, match="mode"):
        build("kling-video-4-0-flash", options={"mode": "1080p"})
    with pytest.raises(VidoGridError, match="requires at least 1 reference videos"):
        build("kling-video-motion-4", image_urls=["subject"])
    with pytest.raises(VidoGridError, match="requires at least 1 reference images"):
        build("kling-video-motion-3", video_urls=["motion"])
    with pytest.raises(VidoGridError, match="Allowed options"):
        build("kling-video-motion", options={"duration": 5})  # length follows the reference video
    with pytest.raises(VidoGridError, match="requires at least 1 reference videos"):
        build("kling-video-3-0-edit")
    with pytest.raises(VidoGridError, match="does not support reference videos"):
        build("kling-video-2-6", video_urls=["v"])


def test_flux_and_minimax_always_send_what_the_backend_needs():
    _, f = build("flux-3")
    assert f["model"] == "flux-3" and f["mode"] == "vip" and f["duration"] == 5
    with pytest.raises(VidoGridError, match="does not support reference videos"):
        build("flux-3", video_urls=["v"])
    _, f = build("minimax-h3", image_urls=["i"], video_urls=["v"], audio_urls=["a"])
    assert f["mode"] == "standard" and f["ref_audios"] == ["a"]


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
    for model in ("nano-banana-2.1", "veo-3.1-lite", "omni-1.2-flash", "veo-extend", "seedance-2.0", "kling-video-4-0",
                  "flux-3", "minimax-h3", "gpt-image-2"):
        assert registry.get_model(model).price_platform == "web", model
    for model in ("grok-image", "grok-imagine-video-1.5", "vela-ai-video", "muse-ai-video"):
        assert registry.get_model(model).price_platform is None, model


async def test_list_and_describe_tools():
    out = await server.list_models(kind="video", family="veo")
    assert out["count"] == 2 and all(m["family"] == "veo" for m in out["models"])
    out = await server.list_models(kind="extend")
    assert {m["id"] for m in out["models"]} == {
        "veo-extend", "grok-imagine-video-1.5-extend", "grok-imagine-video-1.5-lite-extend", "seedance-extend",
        "seedance-2.5-draft-upgrade", "kling-video-4-5-draft-upgrade"}
    d = await server.describe_model("omni-1.2-flash")
    assert d["options"]["duration"]["range"] == [3, 15]


@respx.mock
async def test_generate_video_sends_form_to_right_endpoint():
    route = respx.post(f"{BASE}/video-gen/seedance-v2").mock(return_value=httpx.Response(
        200, json={"uuid": "u1", "model_name": "seedance-2.0", "estimated_credit": 60}))
    out = await server.generate_video("a dog surfing", model="seedance-2.0", options={"duration": 5},
                                      reference_audio_urls=["https://x/a.mp3"])
    body = route.calls[0].request.content.decode()
    assert "model=seedance-2.0" in body and "duration=5" in body and "mode=omni" in body
    assert "reference_audios=https%3A%2F%2Fx%2Fa.mp3" in body
    assert out["uuid"] == "u1" and out["estimated_credit"] == 60


@respx.mock
async def test_v2_endpoints_are_called_under_uapi_v2():
    route = respx.post("https://api.vidogrid.ai/uapi/v2/imagen/grok").mock(
        return_value=httpx.Response(200, json={"uuid": "g1"}))
    await server.generate_image("a fox", model="grok-image", reference_history_uuids=["h"])
    assert route.called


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
        await server.generate_video("a lake at dawn", model="veo-3.1-lite")


def test_only_the_google_models_the_api_still_serves_are_offered():
    ids = {m.id for m in registry.all_models() if m.family in ("nano-banana", "veo") and m.kind != "extend"}
    assert ids == {"nano-banana-2.1", "nano-banana-3", "nano-banana-2-lite", "veo-3.1-lite", "omni-1.2-flash"}
    for gone in ("nano-banana-pro", "nano-banana-2", "veo-3.1", "veo-3.1-fast", "veo-2", "omni-flash", "omni-1.1-flash"):
        with pytest.raises(VidoGridError, match="Unknown model"):
            registry.get_model(gone)


def test_8k_is_nano_banana_3_only():
    assert build("nano-banana-3", options={"resolution": "8K"})[1]["resolution"] == "8K"
    for model in ("nano-banana-2.1", "nano-banana-2-lite"):
        with pytest.raises(VidoGridError, match="resolution"):
            build(model, options={"resolution": "8K"})


def test_omni_1_2_durations_and_frames():
    for seconds in (3, 15):
        assert build("omni-1.2-flash", options={"duration": seconds})[1]["duration"] == seconds
    for seconds in (2, 16):
        with pytest.raises(VidoGridError, match="duration"):
            build("omni-1.2-flash", options={"duration": seconds})
    # Start + end frame caps the length at 10s; one frame or ingredient images do not.
    assert build("omni-1.2-flash", options={"duration": 10}, image_urls=["a", "b"])[1]["duration"] == 10
    with pytest.raises(VidoGridError, match="at most 10 seconds"):
        build("omni-1.2-flash", options={"duration": 11}, image_urls=["a", "b"])
    build("omni-1.2-flash", options={"duration": 15}, image_urls=["a"])
    build("omni-1.2-flash", options={"duration": 15, "mode_image": "ingredient"}, image_urls=["a", "b"])
    with pytest.raises(VidoGridError, match="at most 2 images"):
        build("veo-3.1-lite", image_urls=["a", "b", "c"])
    build("veo-3.1-lite", options={"mode_image": "ingredient"}, image_urls=["a", "b", "c"])


def test_omni_1_2_edits_one_reference_video_in_ingredient_mode():
    _, f = build("omni-1.2-flash", video_urls=["v"])
    assert f["ref_videos"] == ["v"] and f["mode_image"] == "ingredient"  # filled in: the backend default is frame
    with pytest.raises(VidoGridError, match="ingredient"):
        build("omni-1.2-flash", options={"mode_image": "frame"}, video_urls=["v"])
    with pytest.raises(VidoGridError, match="at most 1 reference videos"):
        build("omni-1.2-flash", video_urls=["v1", "v2"])
    with pytest.raises(VidoGridError, match="does not support reference videos"):
        build("veo-3.1-lite", video_urls=["v"])


@respx.mock
async def test_default_models_are_supported():
    image = respx.post(f"{BASE}/generate_image").mock(return_value=httpx.Response(200, json={"uuid": "i"}))
    video = respx.post(f"{BASE}/video-gen/veo").mock(return_value=httpx.Response(200, json={"uuid": "v"}))
    await server.generate_image("a fox")
    await server.generate_video("a fox")
    assert "nano-banana-2.1" in image.calls[0].request.content.decode()
    assert "veo-3.1-lite" in video.calls[0].request.content.decode()


# ---------------------------------------------------------------- models added 2026-12
def test_nano_banana_3_has_8k_and_the_wide_ratio_list():
    assert build("nano-banana-3", options={"resolution": "8K", "aspect_ratio": "8:1"})[1]["resolution"] == "8K"
    assert build("nano-banana-2.1", options={"aspect_ratio": "4:5"})[1]["aspect_ratio"] == "4:5"
    with pytest.raises(VidoGridError, match="aspect_ratio"):
        build("nano-banana-2-lite", options={"aspect_ratio": "4:5"})


def test_seedance_26_and_happywan_use_the_v2_route():
    for model, res, seconds, images in (("seedance-2.6", "4k", 30, 30), ("seedance-2.6-flash", "480p", 30, 10),
                                        ("happywan", "480p", 45, 50), ("happywan-prime", "1080p", 45, 50)):
        ep, f = build(model, options={"resolution": res, "duration": seconds}, image_urls=["i"] * images)
        assert ep == "/video-gen/seedance-v2" and f["model"] == model and f["mode"] == "omni"
        assert len(f["reference_images"]) == images
        with pytest.raises(VidoGridError, match="duration"):
            build(model, options={"duration": seconds + 1})
        with pytest.raises(VidoGridError, match=f"at most {images} reference images"):
            build(model, image_urls=["i"] * (images + 1))
        _, f = build(model, options={"mode": "frames"}, image_urls=["start", "end"])
        assert f["start_frame"] == "start" and f["last_frame"] == "end" and "reference_images" not in f
        with pytest.raises(VidoGridError, match="only start/last frame images"):
            build(model, options={"mode": "frames"}, image_urls=["a"], video_urls=["v"])
    for model, res in (("seedance-2.6", "480p"), ("seedance-2.6-flash", "4k"), ("happywan", "4k")):
        with pytest.raises(VidoGridError, match="resolution"):
            build(model, options={"resolution": res})


def test_prompt_limits_follow_the_model():
    assert build("seedance-2.6", prompt="x" * 15000)
    with pytest.raises(VidoGridError, match="at most 15000"):
        build("seedance-2.6", prompt="x" * 15001)
    assert build("happywan", prompt="x" * 20000)
    with pytest.raises(VidoGridError, match="at most 10000"):
        build("kling-video-4-5-preview", prompt="x" * 10001)


def test_kling_45_preview_frames_ingredients_and_upgrade():
    ep, f = build("kling-video-4-5-preview", options={"duration": 45, "aspect_ratio": "21:9"}, image_urls=["a", "b"])
    assert ep == "/video-gen/kling" and f["mode"] == "480p" and f["ref_images"] == ["a", "b"]
    with pytest.raises(VidoGridError, match="at most 2 images"):
        build("kling-video-4-5-preview", image_urls=["a", "b", "c"])
    assert build("kling-video-4-5-preview", options={"mode_image": "ingredient"}, image_urls=["i"] * 10)
    with pytest.raises(VidoGridError, match="mode"):
        build("kling-video-4-5-preview", options={"mode": "720p"})
    with pytest.raises(VidoGridError, match="does not support reference videos"):
        build("kling-video-4-5-preview", video_urls=["v"])
    ep, f = build("kling-video-4-5-draft-upgrade", prompt="", history_uuids=["d1"])
    assert ep == "/video-gen/kling/upgrade-draft" and f == {"ref_history": ["d1"]}


def test_muse_2_references():
    ep, f = build("muse-2", options={"duration": 30}, image_urls=["u"] * 9, history_uuids=["h"], audio_urls=["a"])
    assert ep == "/video-gen/muse-2" and "model" not in f and "image_mode" not in f
    assert len(f["file_urls"]) == 9 and f["ref_history"] == ["h"] and f["ref_audios"] == ["a"]
    _, f = build("muse-2", options={"image_mode": "frame"}, image_urls=["s", "e"], audio_urls=["a"])
    assert f["first_frame"] == "s" and f["last_frame"] == "e" and f["ref_audios"] == ["a"] and "file_urls" not in f
    assert len(build("muse-2", video_urls=["v"] * 5)[1]["ref_videos"]) == 5
    with pytest.raises(VidoGridError, match="not both"):
        build("muse-2", image_urls=["u"], video_urls=["v"])
    with pytest.raises(VidoGridError, match="not both"):
        build("muse-2", history_uuids=["h"], video_urls=["v"])
    with pytest.raises(VidoGridError, match="at most 10 reference images"):
        build("muse-2", image_urls=["u"] * 10, history_uuids=["h"])
    with pytest.raises(VidoGridError, match="must be image URLs"):
        build("muse-2", options={"image_mode": "frame"}, history_uuids=["h"])
    with pytest.raises(VidoGridError, match="duration"):
        build("muse-2", options={"duration": 31})


def test_kling_21_is_removed():
    for model in ("kling-video-2-1-5s", "kling-video-2-1-10s"):
        with pytest.raises(VidoGridError, match="Unknown model"):
            registry.get_model(model)


@respx.mock
async def test_draft_upgrade_sends_no_prompt():
    route = respx.post(f"{BASE}/video-gen/kling/upgrade-draft").mock(
        return_value=httpx.Response(200, json={"uuid": "up"}))
    out = await server.extend_video("kling-video-4-5-draft-upgrade", "draft-uuid")
    body = route.calls[0].request.content.decode()
    assert out["uuid"] == "up" and "ref_history=draft-uuid" in body and "prompt" not in body
