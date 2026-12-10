import json

import httpx
import pytest

spacy = pytest.importorskip("spacy")
try:
    NLP = spacy.load("en_core_web_sm", exclude=["tagger", "parser", "attribute_ruler", "lemmatizer", "senter"])
except OSError:  # model not downloaded
    pytest.skip("en_core_web_sm not installed", allow_module_level=True)

from maskguard.config import Config  # noqa: E402
from maskguard.detectors import ner  # noqa: E402
from maskguard.masker import Masker  # noqa: E402
from maskguard.proxy import State, make_app  # noqa: E402
from maskguard.vault import Vault  # noqa: E402

PROSE = "Hi, I'm Maria Gonzalez. John Smith and I met in Lisbon; ask Priya Natarajan in Austin, Texas."


def make_masker(**kw):
    cfg = Config(**kw)
    cfg.detectors["ner"] = True
    m = Masker(cfg, Vault())
    m.engine._ner = NLP  # share one loaded model across tests
    return m


def found(m, text, kind="user_text", source=None):
    return [(text[s.start:s.end], s.type) for s in m.engine.detect(text, kind=kind) if source in (None, s.source)]


def test_prose_entities_masked_and_roundtrip():
    m = make_masker()
    got = found(m, PROSE)
    for v in ["Maria Gonzalez", "John Smith", "Priya Natarajan"]:
        assert (v, "PERSON") in got
    for v in ["Lisbon", "Austin", "Texas"]:
        assert (v, "LOCATION") in got
    masked, _ = m.mask_text(PROSE)
    assert "Maria" not in masked and "<<PERSON_1>>" in masked
    assert m.vault.unmask(masked) == PROSE


def test_scope_skips_tool_results_and_system_by_default():
    m = make_masker()
    assert found(m, PROSE, kind="tool_result", source="ner") == []
    assert found(m, PROSE, kind="system", source="ner") == []
    assert found(m, PROSE, kind="assistant_text")
    m2 = make_masker(ner_scope=["all"])
    assert found(m2, PROSE, kind="tool_result")


def test_code_blocks_are_blanked():
    m = make_masker()
    text = ("Ask Maria Gonzalez about this:\n```python\nclass JsonArg(Config):\n    vault = Vault()\n"
            "    print(JSON, False, Block)\n```\nand `Config.load()` too.")
    assert found(m, text) == [("Maria Gonzalez", "PERSON")]


@pytest.mark.parametrize("ent,label,ok", [
    ("Maria Gonzalez", "PERSON", True), ("Claude", "PERSON", False), ("Anthropic", "ORG", False),
    ("JSON", "PERSON", False), ("JsonArg", "ORG", False), ("tool_use_id", "GPE", False),
    ("out.append(text[pos", "ORG", False), ("maria", "PERSON", False), ("IBM", "ORG", True), ("R2D2", "PERSON", False),
])
def test_keep_filter(ent, label, ok):
    assert ner.keep(ent, label) is ok


def test_chunking_preserves_offsets():
    filler = "The weather was fine and nothing happened.\n" * 40
    text = filler + "Then Maria Gonzalez arrived.\n" + filler + "Later John Smith left for Lisbon.\n" + filler
    hits = [(text[s:e], t) for s, e, t in ner.detect(NLP, text, size=300)]
    assert ("Maria Gonzalez", "PERSON") in hits and ("John Smith", "PERSON") in hits and ("Lisbon", "LOCATION") in hits
    assert list(ner.chunks("a\n" * 1000, 50))[-1][0] > 0


@pytest.fixture
def anyio_backend():
    return "asyncio"


def _proxy(cfg):
    sent = []

    def handler(req):
        sent.append(req.content)
        body = req.content.decode()
        names = sorted(set(__import__("re").findall(r"<<PERSON_\d+>>", body)))
        return httpx.Response(200, json={"id": "m", "type": "message", "role": "assistant",
                                         "content": [{"type": "text", "text": "Hello " + " and ".join(names)}]})

    state = State(cfg, client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    state.masker.engine._ner = NLP
    return state, sent, httpx.AsyncClient(transport=httpx.ASGITransport(app=make_app(state)), base_url="http://p")


@pytest.mark.anyio
async def test_end_to_end_names_never_reach_upstream():
    cfg = Config(review_mode="off", upstream="https://up.test")
    cfg.detectors["ner"] = True
    state, sent, client = _proxy(cfg)
    r = await client.post("/v1/messages", json={"model": "m", "max_tokens": 5, "messages": [
        {"role": "user", "content": "Draft a note from Maria Gonzalez to John Smith."}]})
    assert r.status_code == 200
    assert "Maria" not in sent[0].decode() and "Smith" not in sent[0].decode()
    text = r.json()["content"][0]["text"]
    assert "Maria Gonzalez" in text and "John Smith" in text


@pytest.mark.anyio
async def test_missing_model_fails_closed():
    cfg = Config(review_mode="off", upstream="https://up.test", ner_model="no_such_model_xyz")
    cfg.detectors["ner"] = True
    state, sent, client = _proxy(cfg)
    state.masker.engine._ner = None  # force a real load attempt
    r = await client.post("/v1/messages", json={"model": "m", "max_tokens": 5,
                                                "messages": [{"role": "user", "content": "hi Maria"}]})
    assert r.status_code == 403 and sent == []
    assert "fail closed" in json.loads(r.text)["error"]["message"]
