import httpx
import pytest
import respx

from vidogrid_mcp import server
from vidogrid_mcp.client import VidoGridClient, VidoGridError

BASE = "https://api.vidogrid.ai/uapi/v1"


@pytest.fixture(autouse=True)
def client(monkeypatch):
    c = VidoGridClient(api_key="test-key", base_url="https://api.vidogrid.ai")
    monkeypatch.setattr(server, "_client", c)
    return c


@respx.mock
async def test_get_account():
    route = respx.get(f"{BASE}/account").mock(return_value=httpx.Response(200, json={
        "full_name": "Demo", "plan_id": "FP0001",
        "user_credit": {"available_credit": 100, "locked_credit": 5}}))
    out = await server.get_account()
    assert out == {"name": "Demo", "plan_id": "FP0001", "available_credit": 100, "locked_credit": 5}
    assert route.calls[0].request.headers["x-api-key"] == "test-key"
    assert route.calls[0].request.headers["user-agent"].startswith("vidogrid-mcp/")


@respx.mock
async def test_generate_image_returns_job():
    respx.post(f"{BASE}/generate_image").mock(return_value=httpx.Response(200, json={
        "uuid": "abc", "status_desc": "Processing", "model_name": "nano-banana-pro"}))
    out = await server.generate_image(prompt="a fox")
    assert out["uuid"] == "abc" and "get_generation" in out["next_step"]


@respx.mock
async def test_get_generation_done_has_urls():
    respx.get(f"{BASE}/history/abc").mock(return_value=httpx.Response(200, json={
        "uuid": "abc", "type": "video", "status": 2, "status_desc": "COMPLETED",
        "error_code": "", "generated_video": [{"video_url": "https://x/v.mp4"}]}))
    out = await server.get_generation("abc")
    assert out["done"] and out["video_urls"] == ["https://x/v.mp4"]


@respx.mock
async def test_get_generation_failed():
    respx.get(f"{BASE}/history/abc").mock(return_value=httpx.Response(200, json={
        "uuid": "abc", "status": 3, "status_desc": "FAILED",
        "error_code": "X", "error_message": "bad prompt"}))
    out = await server.get_generation("abc")
    assert out["failed"] and not out["done"] and out["error"] == "bad prompt"


@respx.mock
async def test_insufficient_credit_message():
    respx.post(f"{BASE}/video-gen/veo").mock(return_value=httpx.Response(
        400, json={"detail": {"error_code": "NOT_ENOUGH_CREDIT", "error_message": "x"}}))
    with pytest.raises(VidoGridError, match="Top up"):
        await server.generate_video(prompt="a lake")


@respx.mock
async def test_bad_key():
    respx.get(f"{BASE}/account").mock(return_value=httpx.Response(
        404, json={"detail": {"error_code": "API_KEY_NOT_FOUND"}}))
    with pytest.raises(VidoGridError, match="Invalid or missing API key"):
        await server.get_account()


async def test_missing_key(monkeypatch):
    monkeypatch.setattr(server, "_client", VidoGridClient(api_key=""))
    with pytest.raises(VidoGridError, match="No API key configured"):
        await server.get_account()


# ------------------------------------------------------------------ VidoGrid-specific responses
@pytest.mark.parametrize("status,code", [(400, "API_KEY_REQUIRED"), (404, "API_KEY_NOT_FOUND"), (404, "USER_NOT_FOUND")])
@respx.mock
async def test_uapi_auth_codes_are_auth_errors_without_401(status, code):
    # uapi never answers 401; the error_code is what marks a refused key.
    from vidogrid_mcp.client import VidoGridAuthError

    respx.get(f"{BASE}/account").mock(return_value=httpx.Response(status, json={"detail": {"error_code": code}}))
    with pytest.raises(VidoGridAuthError, match="Invalid or missing API key"):
        await server.get_account()


@respx.mock
async def test_policy_violation_and_stopped_are_failures():
    for status, desc in ((-2, "POLICY_VIOLATION"), (4, "STOPPED")):
        respx.get(f"{BASE}/history/p").mock(return_value=httpx.Response(200, json={
            "uuid": "p", "status": status, "status_desc": desc, "error_code": ""}))
        out = await server.get_generation("p")
        assert out["failed"] and not out["done"] and out["status"] == "failed"


@respx.mock
async def test_still_processing_sub_states():
    for status in (-1, 0, 1, 11, 14):
        respx.get(f"{BASE}/history/q").mock(return_value=httpx.Response(200, json={"uuid": "q", "status": status}))
        out = await server.get_generation("q")
        assert out["status"] == "processing" and not out["done"] and not out["failed"]


@respx.mock
async def test_completed_image_exposes_generated_image_uuids():
    respx.get(f"{BASE}/history/img").mock(return_value=httpx.Response(200, json={
        "uuid": "img", "type": "image", "status": 2, "status_desc": "COMPLETED",
        "generated_image": [{"uuid": "gi-1", "image_url": "https://x/1.png"}, {"uuid": "gi-2", "image_url": None}]}))
    out = await server.get_generation("img")
    assert out["image_urls"] == ["https://x/1.png"] and out["image_uuids"] == ["gi-1"]


@respx.mock
async def test_rate_limit_mentions_retry_after():
    respx.post(f"{BASE}/generate_image").mock(return_value=httpx.Response(
        429, headers={"Retry-After": "12"}, json={"detail": {"error_code": "RATE_LIMIT_ERROR", "retry_after": 12}}))
    with pytest.raises(VidoGridError, match="Retry in 12 seconds"):
        await server.generate_image(prompt="a fox")


def test_storyboard_tool_is_gone():
    assert not hasattr(server, "generate_storyboard")


@pytest.mark.parametrize("history, used, estimated", [
    # Running: used_credit is still 0, so only the locked estimate is shown.
    ({"status": 0, "used_credit": 0, "estimated_credit": 3}, None, 3),
    # Completed: the final charge.
    ({"status": 2, "used_credit": 3, "estimated_credit": 3}, 3, None),
    # Failed: refunded, so 0 whatever the record says.
    ({"status": 3, "used_credit": 0, "estimated_credit": 3, "error_code": "X"}, 0, None),
    # Older backend without estimated_credit: nothing rather than a misleading 0.
    ({"status": 0, "used_credit": 0}, None, None),
])
def test_summarize_credits(history, used, estimated):
    out = server._summarize(history)
    assert out["credits_used"] == used
    assert out.get("credits_estimated") == estimated
