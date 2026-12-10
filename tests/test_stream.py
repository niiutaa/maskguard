import json

import pytest

from maskguard.stream import AnthropicStreamTransformer, SSEParser, StreamUnmasker
from maskguard.vault import Vault


def vault():
    v = Vault()
    assert v.placeholder_for("jane@example.com", "EMAIL") == "<<EMAIL_1>>"
    assert v.placeholder_for('C:\\path "q"\nline2', "SECRET") == "<<SECRET_1>>"
    return v


TEXT = "Hi <<EMAIL_1>>, << email_1 >> and <<SECRET_1>>; a << b, <<NOPE_7>>, end <"
EXPECT = 'Hi jane@example.com, jane@example.com and C:\\path "q"\nline2; a << b, <<NOPE_7>>, end <'


def run_chunks(chunks, json_mode=False):
    u = StreamUnmasker(vault(), json_mode)
    return "".join(u.feed(c) for c in chunks) + u.flush()


def test_every_single_split():
    for i in range(len(TEXT) + 1):
        assert run_chunks([TEXT[:i], TEXT[i:]]) == EXPECT, i


def test_every_double_split():
    n = len(TEXT)
    for i in range(n + 1):
        for j in range(i, n + 1):
            assert run_chunks([TEXT[:i], TEXT[i:j], TEXT[j:]]) == EXPECT, (i, j)


def test_char_by_char_and_low_latency():
    u = StreamUnmasker(vault())
    out = []
    for ch in "plain text with no angle brackets":
        out.append(u.feed(ch))
    assert all(len(o) == 1 for o in out)  # nothing held when no '<' in flight


def test_json_mode_every_split():
    raw = json.dumps({"to": "<<EMAIL_1>>", "k": "<<SECRET_1>>"})
    for i in range(len(raw) + 1):
        got = json.loads(run_chunks([raw[:i], raw[i:]], json_mode=True))
        assert got == {"to": "jane@example.com", "k": 'C:\\path "q"\nline2'}, i


def sse_events(text_blocks):
    out = 'event: message_start\ndata: {"type":"message_start","message":{"id":"m","type":"message","role":"assistant","content":[]}}\n\n'
    for idx, (kind, parts) in enumerate(text_blocks):
        if kind == "text":
            out += f'event: content_block_start\ndata: {{"type":"content_block_start","index":{idx},"content_block":{{"type":"text","text":""}}}}\n\n'
            for p in parts:
                out += "event: content_block_delta\ndata: " + json.dumps({"type": "content_block_delta", "index": idx, "delta": {"type": "text_delta", "text": p}}) + "\n\n"
        else:
            out += f'event: content_block_start\ndata: {{"type":"content_block_start","index":{idx},"content_block":{{"type":"tool_use","id":"t1","name":"Bash","input":{{}}}}}}\n\n'
            for p in parts:
                out += "event: content_block_delta\ndata: " + json.dumps({"type": "content_block_delta", "index": idx, "delta": {"type": "input_json_delta", "partial_json": p}}) + "\n\n"
        out += f'event: content_block_stop\ndata: {{"type":"content_block_stop","index":{idx}}}\n\n'
    out += 'event: message_stop\ndata: {"type":"message_stop"}\n\n'
    return out


def reassemble(sse_text):
    p = SSEParser()
    texts, jsons = {}, {}
    for ev, data, _ in p.feed(sse_text.encode(), final=True):
        d = json.loads(data)
        if d["type"] == "content_block_delta":
            dl = d["delta"]
            if dl["type"] == "text_delta":
                texts[d["index"]] = texts.get(d["index"], "") + dl["text"]
            else:
                jsons[d["index"]] = jsons.get(d["index"], "") + dl["partial_json"]
    return texts, {k: json.loads(v) for k, v in jsons.items()}


@pytest.mark.parametrize("cut", range(0, 40))
def test_sse_transform_split_bytes_and_deltas(cut):
    cmd = json.dumps({"command": "mail <<EMAIL_1>> < x.txt"})
    up = sse_events([("text", ["Send to <<EM", "AIL_1>> now"]), ("tool", [cmd[:cut], cmd[cut:]])])
    raw = up.encode()
    tr = AnthropicStreamTransformer(vault())
    parser = SSEParser()
    out = []
    # split the upstream byte stream at every position modulo a stride
    for i in range(0, len(raw), 7):
        chunk = raw[i:i + 7]
        for ev, data, rawb in parser.feed(chunk):
            out += tr.transform(ev, data, rawb)
    for ev, data, rawb in parser.feed(b"", final=True):
        out += tr.transform(ev, data, rawb)
    texts, jsons = reassemble("".join(out))
    assert texts[0] == "Send to jane@example.com now"
    assert jsons[1] == {"command": "mail jane@example.com < x.txt"}


def test_utf8_split_inside_multibyte():
    s = 'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"日本😀"}}\n\n'.encode()
    p = SSEParser()
    got = []
    for i in range(len(s)):
        got += list(p.feed(s[i:i + 1]))
    assert json.loads(got[0][1])["delta"]["text"] == "日本😀"
