"""Streaming unmask.

StreamUnmasker holds back only a trailing fragment that could still become a
placeholder ("<", "<<EMA", "<<EMAIL_1>") -- at most 64 chars -- and releases
everything else immediately, so latency stays at chunk granularity.
"""
from __future__ import annotations

import codecs
import json
from collections.abc import AsyncIterator, Iterator

from . import placeholder as ph
from .vault import Vault


class StreamUnmasker:
    def __init__(self, vault: Vault, json_mode: bool = False) -> None:
        self.vault = vault
        self.json_mode = json_mode
        self.buf = ""

    def _hold_index(self) -> int:
        b = self.buf
        i = b.find("<", max(0, len(b) - ph.MAX_PLACEHOLDER_LEN))
        while i != -1:
            if ph.is_viable_prefix(b[i:]):
                return i
            i = b.find("<", i + 1)
        return len(b)

    def feed(self, chunk: str) -> str:
        self.buf += chunk
        i = self._hold_index()
        out, self.buf = self.buf[:i], self.buf[i:]
        return self.vault.unmask(out, json_escape=self.json_mode) if out else ""

    def flush(self) -> str:
        out, self.buf = self.buf, ""
        return self.vault.unmask(out, json_escape=self.json_mode) if out else ""


def unmask_anthropic_message(msg: dict, vault: Vault) -> dict:
    if not isinstance(msg, dict):
        return msg
    out = dict(msg)
    content = msg.get("content")
    if isinstance(content, list):
        out["content"] = [
            b if isinstance(b, dict) and b.get("type") in ("thinking", "redacted_thinking") else vault.unmask_obj(b)
            for b in content
        ]
    return out


def unmask_openai_response(resp: dict, vault: Vault) -> dict:
    out = dict(resp)
    choices = []
    for c in resp.get("choices") or []:
        c = dict(c)
        msg = dict(c.get("message") or {})
        if isinstance(msg.get("content"), str):
            msg["content"] = vault.unmask(msg["content"])
        tcs = []
        for tc in msg.get("tool_calls") or []:
            tc = json.loads(json.dumps(tc))
            fn = tc.get("function") or {}
            if isinstance(fn.get("arguments"), str):
                fn["arguments"] = vault.unmask(fn["arguments"], json_escape=True)
            tcs.append(tc)
        if tcs:
            msg["tool_calls"] = tcs
        if msg:
            c["message"] = msg
        choices.append(c)
    if choices:
        out["choices"] = choices
    return out


# ---------------------------------------------------------------------------
# SSE plumbing

class SSEParser:
    """Incremental bytes -> (event_name, data_str, raw_block) parser."""

    def __init__(self) -> None:
        self._dec = codecs.getincrementaldecoder("utf-8")()
        self._buf = ""

    def feed(self, data: bytes, final: bool = False) -> Iterator[tuple[str | None, str | None, str]]:
        self._buf += self._dec.decode(data, final=final)
        self._buf = self._buf.replace("\r\n", "\n")
        while True:
            i = self._buf.find("\n\n")
            if i == -1:
                break
            block, self._buf = self._buf[:i], self._buf[i + 2:]
            yield self._parse(block)
        if final and self._buf.strip():
            block, self._buf = self._buf, ""
            yield self._parse(block)

    @staticmethod
    def _parse(block: str):
        event, data = None, []
        for line in block.split("\n"):
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data.append(line[5:][1:] if line[5:6] == " " else line[5:])
        return event, ("\n".join(data) if data else None), block


def sse(event: str | None, data: str) -> str:
    return (f"event: {event}\n" if event else "") + f"data: {data}\n\n"


class AnthropicStreamTransformer:
    def __init__(self, vault: Vault) -> None:
        self.vault = vault
        self.blocks: dict[int, StreamUnmasker | None] = {}

    def transform(self, event: str | None, data: str | None, raw: str) -> list[str]:
        if data is None:
            return [raw + "\n\n"]
        try:
            d = json.loads(data)
        except ValueError:
            return [raw + "\n\n"]
        t = d.get("type", event)
        v = self.vault
        if t == "message_start":
            d["message"] = unmask_anthropic_message(d.get("message", {}), v)
        elif t == "content_block_start":
            idx, cb = d.get("index"), d.get("content_block") or {}
            ct = cb.get("type")
            if ct == "text":
                u = self.blocks[idx] = StreamUnmasker(v)
                if cb.get("text"):
                    cb["text"] = u.feed(cb["text"])
            elif ct in ("tool_use", "server_tool_use"):
                self.blocks[idx] = StreamUnmasker(v, json_mode=True)
                d["content_block"] = v.unmask_obj(cb)
            elif ct in ("thinking", "redacted_thinking"):
                self.blocks[idx] = None
            else:
                self.blocks[idx] = None
                d["content_block"] = v.unmask_obj(cb)
        elif t == "content_block_delta":
            idx, delta = d.get("index"), d.get("delta") or {}
            u = self.blocks.get(idx)
            field = {"text_delta": "text", "input_json_delta": "partial_json"}.get(delta.get("type"))
            if u is not None and field:
                delta[field] = u.feed(delta.get(field, ""))
                if not delta[field]:
                    return []  # fully held back; released on a later delta or at block stop
        elif t == "content_block_stop":
            idx = d.get("index")
            u = self.blocks.pop(idx, None)
            out = []
            if u is not None:
                rest = u.flush()
                if rest:
                    dt = "input_json_delta" if u.json_mode else "text_delta"
                    fld = "partial_json" if u.json_mode else "text"
                    out.append(sse("content_block_delta", json.dumps(
                        {"type": "content_block_delta", "index": idx, "delta": {"type": dt, fld: rest}},
                        ensure_ascii=False)))
            out.append(sse(event, json.dumps(d, ensure_ascii=False)))
            return out
        elif t == "error":
            d = v.unmask_obj(d)
        else:
            return [raw + "\n\n"]
        return [sse(event, json.dumps(d, ensure_ascii=False))]

    def finish(self) -> list[str]:
        return []  # unterminated blocks: drop held fragments (never more than a placeholder prefix)


class OpenAIStreamTransformer:
    def __init__(self, vault: Vault) -> None:
        self.vault = vault
        self.text: dict[int, StreamUnmasker] = {}
        self.args: dict[tuple[int, int], StreamUnmasker] = {}
        self.last: dict | None = None

    def _flush_choice(self, ci: int, template: dict) -> list[str]:
        out = []
        u = self.text.pop(ci, None)
        rest = u.flush() if u else ""
        tcs = []
        for (c, ti), au in list(self.args.items()):
            if c == ci:
                r = au.flush()
                del self.args[(c, ti)]
                if r:
                    tcs.append({"index": ti, "function": {"arguments": r}})
        if rest or tcs:
            delta = {}
            if rest:
                delta["content"] = rest
            if tcs:
                delta["tool_calls"] = tcs
            chunk = {k: template[k] for k in ("id", "object", "created", "model") if k in template}
            chunk["choices"] = [{"index": ci, "delta": delta, "finish_reason": None}]
            out.append(sse(None, json.dumps(chunk, ensure_ascii=False)))
        return out

    def transform(self, event, data, raw) -> list[str]:
        if data is None:
            return [raw + "\n\n"]
        if data.strip() == "[DONE]":
            out = []
            for ci in sorted({*self.text, *(c for c, _ in self.args)}):
                out += self._flush_choice(ci, self.last or {})
            return out + [raw + "\n\n"]
        try:
            d = json.loads(data)
        except ValueError:
            return [raw + "\n\n"]
        self.last = d
        out: list[str] = []
        for c in d.get("choices") or []:
            ci = c.get("index", 0)
            delta = c.get("delta") or {}
            if isinstance(delta.get("content"), str):
                u = self.text.setdefault(ci, StreamUnmasker(self.vault))
                delta["content"] = u.feed(delta["content"])
            for tc in delta.get("tool_calls") or []:
                fn = tc.get("function") or {}
                if isinstance(fn.get("arguments"), str):
                    u = self.args.setdefault((ci, tc.get("index", 0)), StreamUnmasker(self.vault, json_mode=True))
                    fn["arguments"] = u.feed(fn["arguments"])
            if c.get("finish_reason"):
                out += self._flush_choice(ci, d)
        if "error" in d:
            d = self.vault.unmask_obj(d)
        return out + [sse(event, json.dumps(d, ensure_ascii=False))]

    def finish(self) -> list[str]:
        return []


async def transform_stream(chunks: AsyncIterator[bytes], transformer) -> AsyncIterator[bytes]:
    parser = SSEParser()
    async for chunk in chunks:
        for ev, data, raw in parser.feed(chunk):
            for s in transformer.transform(ev, data, raw):
                yield s.encode("utf-8")
    for ev, data, raw in parser.feed(b"", final=True):
        for s in transformer.transform(ev, data, raw):
            yield s.encode("utf-8")
    for s in transformer.finish():
        yield s.encode("utf-8")
