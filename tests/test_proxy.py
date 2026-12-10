"""Integration: client -> proxy (ASGI) -> mock upstream (httpx.MockTransport)."""
import asyncio
import json
import re

import httpx
import pytest

from maskguard import placeholder as ph
from maskguard.config import Config
from maskguard.proxy import State, make_app

SEEDED = {
    "EMAIL": "jane.doe@example.com",
    "PHONE": "+44 20 7946 0958",
    "CREDIT_CARD": "4111 1111 1111 1111",
    "SSN": "123-45-6789",
    "API_KEY": "AKIAIOSFODNN7EXAMPLE",
    "CLIENT": "Globex",
}
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


class Upstream:
    """Echoes every placeholder it receives back, in text and in a tool call."""

    def __init__(self, stream_chunk=5):
        self.bodies: list[bytes] = []
        self.headers: list[httpx.Headers] = []
        self.stream_chunk = stream_chunk

    def handler(self, request: httpx.Request):
        body = request.content
        self.bodies.append(body)
        self.headers.append(request.headers)
        data = json.loads(body) if body else {}
        found = sorted(set(re.findall(r"<<[A-Z_]+_\d+>>", body.decode())))
        if request.url.path.endswith("count_tokens"):
            return httpx.Response(200, json={"input_tokens": 42})
        reply = "I saw: " + " ".join(found)
        tool_input = {"command": "echo " + " ".join(found), "note": "<< " + (found[0][2:].lower() if found else "x") }
        if not data.get("stream"):
            msg = {"id": "msg_1", "type": "message", "role": "assistant", "model": "m",
                   "content": [{"type": "thinking", "thinking": "raw " + " ".join(found), "signature": "sig"},
                               {"type": "text", "text": reply},
                               {"type": "tool_use", "id": "tu_1", "name": "Bash", "input": tool_input}],
                   "stop_reason": "tool_use"}
            return httpx.Response(200, json=msg)
        ev = []
        ev.append(("message_start", {"type": "message_start", "message": {"id": "msg_1", "type": "message", "role": "assistant", "content": []}}))
        ev.append(("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}))
        n = self.stream_chunk
        for i in range(0, len(reply), n):
            ev.append(("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": reply[i:i + n]}}))
        ev.append(("content_block_stop", {"type": "content_block_stop", "index": 0}))
        ev.append(("content_block_start", {"type": "content_block_start", "index": 1, "content_block": {"type": "tool_use", "id": "tu_1", "name": "Bash", "input": {}}}))
        js = json.dumps(tool_input)
        for i in range(0, len(js), n):
            ev.append(("content_block_delta", {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": js[i:i + n]}}))
        ev.append(("content_block_stop", {"type": "content_block_stop", "index": 1}))
        ev.append(("message_stop", {"type": "message_stop"}))
        raw = "".join(f"event: {e}\ndata: {json.dumps(d)}\n\n" for e, d in ev).encode()

        async def gen():
            for i in range(0, len(raw), 13):
                yield raw[i:i + 13]

        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=gen())


def make(review_mode="off", stream_chunk=5, **kw):
    cfg = Config(review_mode=review_mode, terms={"Globex": "CLIENT"}, upstream="https://upstream.test", **kw)
    up = Upstream(stream_chunk)
    state = State(cfg, client=httpx.AsyncClient(transport=httpx.MockTransport(up.handler)))
    app = make_app(state)
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://proxy.test")
    return state, up, client


def request_body(stream=False):
    secret_text = "Contact " + ", ".join(SEEDED.values()) + ". Fake placeholder <<EMAIL_1>> too."
    return {
        "model": "claude-x", "max_tokens": 100, "stream": stream,
        "system": [{"type": "text", "text": f"User email is {SEEDED['EMAIL']}", "cache_control": {"type": "ephemeral"}}],
        "messages": [
            {"role": "user", "content": "earlier: call " + SEEDED["PHONE"]},
            {"role": "assistant", "content": [
                {"type": "thinking", "thinking": "hmm <<PHONE_1>>", "signature": "abc"},
                {"type": "text", "text": "ok"},
                {"type": "tool_use", "id": "tu_0", "name": "Read", "input": {"path": f"/home/{SEEDED['CLIENT']}/x"}}]},
            {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "tu_0", "content": [{"type": "text", "text": "ssn " + SEEDED["SSN"]}]},
                {"type": "text", "text": secret_text},
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "iVBORw0KGgo="}}]},
        ],
    }


def assert_clean(body: bytes):
    s = body.decode()
    for v in SEEDED.values():
        assert v not in s, v
    assert "<<EMAIL_1>>" in s  # minted placeholder present ...
    assert "iVBORw0KGgo=" not in s  # image stripped


async def test_nonstream_roundtrip_and_tool_use():
    state, up, client = make()
    r = await client.post("/v1/messages", json=request_body(), headers={"x-api-key": "k-test", "anthropic-version": "2023-06-01"})
    assert r.status_code == 200, r.text
    assert_clean(up.bodies[0])
    assert up.headers[0]["x-api-key"] == "k-test"  # auth passed through untouched
    sent = json.loads(up.bodies[0])
    assert sent["messages"][1]["content"][0] == {"type": "thinking", "thinking": "hmm <<PHONE_1>>", "signature": "abc"}
    assert sent["system"][0]["cache_control"] == {"type": "ephemeral"}
    out = r.json()
    text = out["content"][1]["text"]
    for v in SEEDED.values():
        assert v in text
    assert "<<EMAIL_1>>" in text  # the user's literal fake placeholder comes back verbatim
    cmd = out["content"][2]["input"]["command"]
    assert SEEDED["EMAIL"] in cmd and SEEDED["API_KEY"] in cmd  # tool call runs with real values
    assert out["content"][2]["input"]["note"] == SEEDED["API_KEY"]  # "<< api_key_1>>" restored tolerantly
    assert state.vault.tolerant_hits >= 1
    assert out["content"][0]["thinking"].startswith("raw <<")  # thinking left signed/unaltered


@pytest.mark.parametrize("chunk", [1, 2, 3, 5, 8, 13])
async def test_stream_roundtrip(chunk):
    state, up, client = make(stream_chunk=chunk)
    async with client.stream("POST", "/v1/messages", json=request_body(stream=True)) as r:
        raw = b"".join([c async for c in r.aiter_raw()])
    assert_clean(up.bodies[0])
    text, js = "", ""
    for block in raw.decode().split("\n\n"):
        for line in block.split("\n"):
            if line.startswith("data: "):
                d = json.loads(line[6:])
                if d["type"] == "content_block_delta":
                    text += d["delta"].get("text", "")
                    js += d["delta"].get("partial_json", "")
    for v in SEEDED.values():
        assert v in text
    cmd = json.loads(js)["command"]
    assert SEEDED["CREDIT_CARD"] in cmd and SEEDED["CLIENT"] in cmd


async def test_consistent_placeholders_across_requests():
    state, up, client = make()
    await client.post("/v1/messages", json=request_body())
    await client.post("/v1/messages", json=request_body())
    assert up.bodies[0] == up.bodies[1]  # deterministic -> prompt caching keeps working


async def test_count_tokens_masked():
    state, up, client = make()
    r = await client.post("/v1/messages/count_tokens", json=request_body())
    assert r.json() == {"input_tokens": 42}
    assert_clean(up.bodies[0])


async def test_strict_block_fails_closed():
    state, up, client = make(strictness={"API_KEY": "block"})
    r = await client.post("/v1/messages", json=request_body())
    assert r.status_code == 403 and "API_KEY" in r.text
    assert up.bodies == []


async def test_attachment_block_policy():
    state, up, client = make(attachments="block")
    r = await client.post("/v1/messages", json=request_body())
    assert r.status_code == 403 and up.bodies == []


async def test_masking_error_fails_closed(monkeypatch):
    state, up, client = make()

    def boom(*a, **k):
        raise RuntimeError("detector crashed")

    monkeypatch.setattr(state.masker.engine, "detect", boom)
    r = await client.post("/v1/messages", json=request_body())
    assert r.status_code == 403 and up.bodies == []


async def test_unknown_post_route_blocked_if_sensitive():
    state, up, client = make()
    r = await client.post("/v1/other", json={"x": SEEDED["EMAIL"]})
    assert r.status_code == 403 and up.bodies == []
    r = await client.post("/v1/other", json={"x": "harmless"})
    assert r.status_code == 200


async def test_openai_route():
    cfg_state, up, client = make()

    def handler(request):
        up.bodies.append(request.content)
        found = re.findall(r"<<[A-Z_]+_\d+>>", request.content.decode())
        return httpx.Response(200, json={"choices": [{"index": 0, "message": {
            "role": "assistant", "content": "got " + " ".join(found),
            "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "f", "arguments": json.dumps({"to": found[0]})}}]}}]})

    cfg_state.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    body = {"model": "gpt", "messages": [
        {"role": "user", "content": "mail " + SEEDED["EMAIL"]},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "c0", "type": "function", "function": {"name": "f", "arguments": json.dumps({"to": SEEDED["EMAIL"]})}}]},
    ]}
    r = await client.post("/v1/chat/completions", json=body)
    assert SEEDED["EMAIL"] not in up.bodies[0].decode()
    out = r.json()["choices"][0]["message"]
    assert SEEDED["EMAIL"] in out["content"]
    assert json.loads(out["tool_calls"][0]["function"]["arguments"]) == {"to": SEEDED["EMAIL"]}


# ---------------------------------------------------------------------------
# review mode

async def wait_pending(state):
    for _ in range(200):
        if state.queue.pending:
            return next(iter(state.queue.pending.values()))
        await asyncio.sleep(0.01)
    raise AssertionError("request was never held")


async def test_review_edit_changes_payload_exactly_as_previewed():
    state, up, client = make(review_mode="typed")
    task = asyncio.create_task(client.post("/v1/messages", json=request_body()))
    p = await wait_pending(state)
    view = p.view(state.masker)
    # typed prompt -> the last user text block is under review
    rows = {r["text"]: r for r in view["spans"]}
    assert SEEDED["SSN"] in rows and SEEDED["CLIENT"] in rows
    # user removes the SSN span (false positive) and adds a manual mask for "Contact"
    state.queue.toggle(p.id, rows[SEEDED["SSN"]]["n"])
    state.queue.add_text(p.id, "Contact", "WORD")
    view2 = p.view(state.masker)
    assert any(r["text"] == SEEDED["SSN"] and not r["active"] for r in view2["spans"])
    preview_bytes = p.masked
    # stale approval is refused
    with pytest.raises(Exception):
        state.queue.approve(p.id, view["payload_sha256"])
    state.queue.approve(p.id, view2["payload_sha256"])
    r = await task
    assert r.status_code == 200
    assert up.bodies[0] == preview_bytes  # byte-for-byte what was approved
    sent = up.bodies[0].decode()
    assert "<<WORD_1>>" in sent and "Contact" not in sent.split("ssn ")[0][-200:]
    # the reviewed segment still masks the SSN in the tool_result (not under review)? It's a different segment:
    assert sent.count(SEEDED["SSN"]) == 1  # only the reviewed text block keeps it raw
    # the decision is remembered: an identical retry is not held again and is identical
    r2 = await client.post("/v1/messages", json=request_body())
    assert r2.status_code == 200 and up.bodies[1] == up.bodies[0]


async def test_review_timeout_rejects():
    state, up, client = make(review_mode="typed", review_timeout=0.3)
    r = await client.post("/v1/messages", json=request_body())
    assert r.status_code == 403 and "timed out" in r.text
    assert up.bodies == []


async def test_review_reject():
    state, up, client = make(review_mode="all")
    task = asyncio.create_task(client.post("/v1/messages", json=request_body()))
    p = await wait_pending(state)
    state.queue.reject(p.id)
    r = await task
    assert r.status_code == 403 and up.bodies == []


async def test_tool_result_turn_only_held_when_detector_fires():
    state, up, client = make(review_mode="typed")
    body = {"model": "m", "max_tokens": 5, "messages": [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "t", "name": "Bash", "input": {"command": "ls"}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": "a.txt b.txt"}]}]}
    # "hi" is a typed prompt in history, but only the last message is reviewable -> not held
    r = await client.post("/v1/messages", json=body)
    assert r.status_code == 200
    body["messages"][2]["content"][0]["content"] = "owner: jane.doe@example.com"
    task = asyncio.create_task(client.post("/v1/messages", json=body))
    p = await wait_pending(state)
    state.queue.approve(p.id, p.sha)
    assert (await task).status_code == 200
