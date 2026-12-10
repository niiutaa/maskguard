import asyncio
import json

import httpx
import pytest

from maskguard import config as config_mod
from maskguard.config import Config
from maskguard.control import make_control_app
from maskguard.proxy import State, make_app

from .test_proxy import SEEDED, Upstream, request_body, wait_pending

pytestmark = pytest.mark.anyio
PORT = 54321
TOKEN = "t0ken-for-tests"
BASE = f"http://127.0.0.1:{PORT}"


@pytest.fixture
def anyio_backend():
    return "asyncio"


def setup(review_mode="typed"):
    cfg = Config(review_mode=review_mode, upstream="https://upstream.test", terms={"Globex": "CLIENT"})
    up = Upstream()
    state = State(cfg, client=httpx.AsyncClient(transport=httpx.MockTransport(up.handler)))
    proxy = httpx.AsyncClient(transport=httpx.ASGITransport(app=make_app(state)), base_url="http://proxy.test")
    ctl = httpx.AsyncClient(transport=httpx.ASGITransport(app=make_control_app(state, TOKEN, [PORT])), base_url=BASE)
    return state, up, proxy, ctl


H = {"X-Maskguard-Token": TOKEN}


async def test_rejects_missing_or_wrong_token():
    _, _, _, ctl = setup()
    assert (await ctl.get("/api/status")).status_code == 401
    assert (await ctl.get("/api/status", headers={"X-Maskguard-Token": "nope"})).status_code == 401
    assert (await ctl.get("/")).status_code == 401
    assert (await ctl.get("/?token=nope")).status_code == 401
    assert (await ctl.get("/api/status?token=" + TOKEN)).status_code == 401  # query token only for the page
    assert (await ctl.get("/api/status", headers=H)).status_code == 200
    page = await ctl.get("/?token=" + TOKEN)
    assert page.status_code == 200 and "maskguard review" in page.text
    assert page.headers["x-frame-options"] == "DENY"


async def test_rejects_cross_origin_and_bad_host():
    _, _, _, ctl = setup()
    r = await ctl.post("/api/dictionary", json={"action": "allow", "term": "x"},
                       headers={**H, "Origin": "https://evil.example"})
    assert r.status_code == 403
    r = await ctl.get("/api/status", headers={**H, "Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403
    r = await ctl.get("/api/status", headers={**H, "Host": "evil.example:54321"})  # DNS rebinding
    assert r.status_code == 403
    r = await ctl.get("/api/status", headers={**H, "Origin": BASE})
    assert r.status_code == 200
    assert "access-control-allow-origin" not in r.headers


async def test_review_via_api_and_dictionary_persists():
    state, up, proxy, ctl = setup()
    task = asyncio.create_task(proxy.post("/v1/messages", json=request_body()))
    p = await wait_pending(state)
    v = (await ctl.get("/api/pending/next", headers=H)).json()["data"]
    assert v["id"] == p.id
    # "always mask" a term via the UI -> persisted + held request recomputed
    r = await ctl.post("/api/dictionary", json={"action": "add_term", "term": "Contact", "type": "WORD"}, headers=H)
    assert r.json()["ok"]
    assert "Contact" in config_mod.load().terms
    v2 = (await ctl.get(f"/api/pending/{p.id}", headers=H)).json()["data"]
    assert v2["payload_sha256"] != v["payload_sha256"]
    payload = (await ctl.get(f"/api/pending/{p.id}/payload", headers=H)).content
    # approving with the stale sha is refused
    r = await ctl.post(f"/api/pending/{p.id}/approve", json={"sha256": v["payload_sha256"]}, headers=H)
    assert r.status_code == 400
    r = await ctl.post(f"/api/pending/{p.id}/approve", json={"sha256": v2["payload_sha256"]}, headers=H)
    assert r.json()["ok"]
    assert (await task).status_code == 200
    assert up.bodies[0] == payload
    assert "Contact" not in up.bodies[0].decode()


async def test_preview_and_vault_endpoints():
    state, _, proxy, ctl = setup(review_mode="off")
    d = (await ctl.post("/api/preview", json={"text": "mail " + SEEDED["EMAIL"]}, headers=H)).json()["data"]
    assert d["masked"] == "mail <<EMAIL_1>>"
    assert len(state.vault) == 0  # preview mints nothing
    await proxy.post("/v1/messages", json=request_body())
    s = (await ctl.get("/api/vault", headers=H)).json()["data"]
    assert "entries" not in s and s["summary"]["EMAIL"] >= 1
    s = (await ctl.get("/api/vault?reveal=1", headers=H)).json()["data"]
    assert any(v == SEEDED["EMAIL"] for _, v in s["entries"])
