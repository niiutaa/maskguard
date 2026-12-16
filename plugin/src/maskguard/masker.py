"""Request masking.

A request is decomposed into *segments*: every string that may carry user
data, with its path in the JSON payload.  Masking = detect spans per segment,
apply the user's remembered review decisions, swap spans for placeholders,
and serialise.  The serialised bytes are exactly what gets forwarded.
"""
from __future__ import annotations

import copy
import hashlib
import json
import threading
from dataclasses import dataclass, field

from .config import Config
from .detectors import Engine
from .detectors.base import Span
from .vault import Vault

# Block fields that never carry user data and must stay byte-identical.
SKIP_KEYS = {"type", "id", "tool_use_id", "name", "signature", "media_type", "cache_control", "role"}
ATTACHMENT_TYPES = {"image", "image_url", "input_audio", "file"}
NO_REVIEW_SOURCES = {"known", "literal"}  # don't re-queue tool results for these


class Blocked(Exception):
    """Fail-closed rejection; message is safe to show (no real values)."""


@dataclass
class Segment:
    id: int
    path: tuple
    text: str
    kind: str  # system | user_text | tool_result | tool_input | assistant_text | document | other
    last: bool
    hash: str = ""
    spans: list[Span] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.hash = hashlib.sha256(self.text.encode("utf-8", "surrogatepass")).hexdigest()


@dataclass
class Decision:
    removed: set[tuple[int, int]] = field(default_factory=set)
    added: list[Span] = field(default_factory=list)


class JsonArg:
    """Path marker: the string at this point holds JSON (OpenAI tool args)."""

    def __repr__(self) -> str:
        return "<json>"


JSONARG = JsonArg()


def apply_spans(text: str, spans: list[Span], vault: Vault) -> str:
    out, pos = [], 0
    for s in spans:
        out.append(text[pos:s.start])
        out.append(vault.placeholder_for(text[s.start:s.end], s.type))
        pos = s.end
    out.append(text[pos:])
    return "".join(out)


def dumps(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class Masker:
    def __init__(self, cfg: Config, vault: Vault) -> None:
        self.cfg = cfg
        self.vault = vault
        self.engine = Engine(cfg, vault)
        self.memory: dict[str, Decision] = {}  # segment hash -> review decision
        self.seen: set[str] = set()  # segment hashes already forwarded
        # Masking may run in a worker thread (so spaCy doesn't stall the event
        # loop); this lock serialises everything that touches engine caches and mints.
        self.lock = threading.RLock()

    # ------------------------------------------------------------------
    # collection
    def _attachment(self, block: dict, where: list) -> dict | None:
        pol = self.cfg.attachments
        if pol == "allow":
            return block
        if pol == "block":
            raise Blocked(f"request contains a {block.get('type')} attachment (attachments = 'block')")
        where.append(block.get("type"))
        return {"type": "text", "text": f"[maskguard: {block.get('type')} attachment removed]"}

    def _walk_generic(self, obj, path, segs, kind, last):
        if isinstance(obj, str):
            segs.append(Segment(len(segs), path, obj, kind, last))
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                self._walk_generic(v, path + (i,), segs, kind, last)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if k not in SKIP_KEYS:
                    self._walk_generic(v, path + (k,), segs, kind, last)

    def _blocks(self, blocks: list, path: tuple, segs: list, last: bool, role: str, stripped: list) -> None:
        for i, b in enumerate(blocks):
            p = path + (i,)
            if not isinstance(b, dict):
                self._walk_generic(b, p, segs, "other", last)
                continue
            t = b.get("type") or ""
            if t in ("thinking", "redacted_thinking"):
                continue  # signed by the API; must round-trip unmodified (never unmasked either)
            if t in ATTACHMENT_TYPES or (t == "document" and b.get("source", {}).get("type") not in ("text", "content")):
                nb = self._attachment(b, stripped)
                blocks[i] = nb
                if nb is not b:
                    continue
                if t != "document":
                    continue
            if t == "text":
                kind = "assistant_text" if role == "assistant" else "user_text"
                segs.append(Segment(len(segs), p + ("text",), b.get("text", ""), kind, last))
                if b.get("citations"):
                    self._walk_generic(b["citations"], p + ("citations",), segs, kind, last)
            elif t in ("tool_use", "server_tool_use"):
                self._walk_generic(b.get("input", {}), p + ("input",), segs, "tool_input", last)
            elif t == "tool_result" or t.endswith("_tool_result"):
                c = b.get("content")
                if isinstance(c, str):
                    segs.append(Segment(len(segs), p + ("content",), c, "tool_result", last))
                elif isinstance(c, list):
                    n0 = len(segs)
                    self._blocks(c, p + ("content",), segs, last, role, stripped)
                    for s in segs[n0:]:
                        s.kind = "tool_result"
                elif c is not None:
                    self._walk_generic(c, p + ("content",), segs, "tool_result", last)
            elif t == "document":
                src = b.get("source", {})
                if src.get("type") == "text":
                    segs.append(Segment(len(segs), p + ("source", "data"), src.get("data", ""), "document", last))
                elif src.get("type") == "content" and isinstance(src.get("content"), list):
                    self._blocks(src["content"], p + ("source", "content"), segs, last, role, stripped)
                for k in ("title", "context"):
                    if isinstance(b.get(k), str):
                        segs.append(Segment(len(segs), p + (k,), b[k], "document", last))
            else:  # unknown block types: mask every string value (fail safe)
                self._walk_generic(b, p, segs, "other", last)

    def collect_anthropic(self, payload: dict) -> tuple[dict, list[Segment], bool, list]:
        """Returns (working copy, segments, is_typed_prompt, stripped attachment types)."""
        work = copy.deepcopy(payload)
        segs: list[Segment] = []
        stripped: list = []
        sysp = work.get("system")
        if isinstance(sysp, str):
            segs.append(Segment(0, ("system",), sysp, "system", False))
        elif isinstance(sysp, list):
            self._blocks(sysp, ("system",), segs, False, "system", stripped)
            for s in segs:
                s.kind = "system"
        msgs = work.get("messages") or []
        typed = False
        for mi, m in enumerate(msgs):
            last = mi == len(msgs) - 1
            role = m.get("role", "user")
            c = m.get("content")
            if isinstance(c, str):
                kind = "assistant_text" if role == "assistant" else "user_text"
                segs.append(Segment(len(segs), ("messages", mi, "content"), c, kind, last))
            elif isinstance(c, list):
                self._blocks(c, ("messages", mi, "content"), segs, last, role, stripped)
            if last and role == "user":
                typed = isinstance(c, str) or not any(
                    isinstance(b, dict) and b.get("type") == "tool_result" for b in (c or []))
        for i, s in enumerate(segs):
            s.id = i
        return work, segs, typed, stripped

    def collect_openai(self, payload: dict) -> tuple[dict, list[Segment], bool, list]:
        work = copy.deepcopy(payload)
        segs: list[Segment] = []
        stripped: list = []
        msgs = work.get("messages") or []
        typed = False
        for mi, m in enumerate(msgs):
            last = mi == len(msgs) - 1
            role = m.get("role", "user")
            kind = {"system": "system", "developer": "system", "assistant": "assistant_text",
                    "tool": "tool_result"}.get(role, "user_text")
            c = m.get("content")
            p = ("messages", mi, "content")
            if isinstance(c, str):
                segs.append(Segment(len(segs), p, c, kind, last))
            elif isinstance(c, list):
                for pi, part in enumerate(c):
                    if isinstance(part, dict) and part.get("type") in ATTACHMENT_TYPES:
                        c[pi] = self._attachment(part, stripped)
                        if c[pi] is part:
                            continue
                    self._walk_generic(c[pi], p + (pi,), segs, kind, last)
            for ti, tc in enumerate(m.get("tool_calls") or []):
                fn = tc.get("function", {})
                ap = ("messages", mi, "tool_calls", ti, "function", "arguments")
                args = fn.get("arguments")
                if isinstance(args, str):
                    try:
                        parsed = json.loads(args)
                    except ValueError:
                        segs.append(Segment(len(segs), ap, args, "tool_input", last))
                    else:
                        self._walk_generic(parsed, ap + (JSONARG,), segs, "tool_input", last)
            if last and role == "user":
                typed = True
        for i, s in enumerate(segs):
            s.id = i
        return work, segs, typed, stripped

    # ------------------------------------------------------------------
    # detection + building
    def detect(self, segs: list[Segment], overrides: dict[int, Decision] | None = None) -> None:
        overrides = overrides or {}
        with self.lock:
            for s in segs:
                d = overrides.get(s.id) or self.memory.get(s.hash) or Decision()
                s.spans = self.engine.detect(s.text, extra=d.added, removed=d.removed, kind=s.kind)

    def check_strictness(self, segs: list[Segment]) -> None:
        bad = sorted({sp.type for s in segs for sp in s.spans if self.cfg.action_for(sp.type) == "block"})
        if bad:
            raise Blocked("request contains data configured as block-only: " + ", ".join(bad))

    def build(self, work: dict, segs: list[Segment]) -> bytes:
        with self.lock:
            return self._build(work, segs)

    def _build(self, work: dict, segs: list[Segment]) -> bytes:
        out = copy.deepcopy(work)
        jsonargs: dict[tuple, object] = {}
        for s in segs:
            masked = apply_spans(s.text, s.spans, self.vault) if s.spans else s.text
            if JSONARG in s.path:
                k = s.path.index(JSONARG)
                prefix, sub = s.path[:k], s.path[k + 1:]
                if prefix not in jsonargs:
                    jsonargs[prefix] = json.loads(_get(out, prefix))
                if sub:
                    _set(jsonargs[prefix], sub, masked)
                else:
                    jsonargs[prefix] = masked
            else:
                _set(out, s.path, masked)
        for prefix, obj in jsonargs.items():
            _set(out, prefix, json.dumps(obj, ensure_ascii=False))
        return dumps(out)

    def review_candidates(self, segs: list[Segment], typed: bool, mode: str) -> list[Segment]:
        if mode == "off":
            return []
        out = []
        for s in segs:
            if s.hash in self.seen:
                continue
            fired = any(sp.source not in NO_REVIEW_SOURCES for sp in s.spans)
            if s.last and (mode == "all" or (typed and s.kind not in ("tool_result",)) or fired):
                out.append(s)
            elif s.kind == "system" and fired:
                out.append(s)
        return out

    def mark_seen(self, segs: list[Segment]) -> None:
        self.seen.update(s.hash for s in segs)

    # convenience for /preview and tests ------------------------------------
    def mask_text(self, text: str, vault: Vault | None = None) -> tuple[str, list[Span]]:
        with self.lock:
            spans = self.engine.detect(text)
            return apply_spans(text, spans, vault if vault is not None else self.vault), spans


def _get(obj, path):
    for k in path:
        obj = obj[k]
    return obj


def _set(obj, path, value):
    for k in path[:-1]:
        obj = obj[k]
    obj[path[-1]] = value
