"""Human-in-the-loop review queue.

A held request keeps its exact masked bytes (`masked`).  Every edit
recomputes them; approval must quote the sha256 of the bytes the reviewer saw,
and those same bytes are forwarded.  Timeout or rejection fails closed.
"""
from __future__ import annotations

import asyncio
import hashlib
import itertools
import time
from collections import OrderedDict
from dataclasses import dataclass, field

from .detectors.base import Span
from .masker import Blocked, Decision, Masker, Segment, apply_spans
from .placeholder import sanitize_type

_ids = itertools.count(1)


class ReviewError(Exception):
    pass


@dataclass
class Pending:
    work: dict
    segs: list[Segment]
    candidates: list[int]  # segment ids shown to the reviewer
    route: str
    timeout: float
    id: int = field(default_factory=lambda: next(_ids))
    created: float = field(default_factory=time.time)
    overrides: dict[int, Decision] = field(default_factory=dict)
    removed_spans: dict[int, dict[tuple[int, int], Span]] = field(default_factory=dict)
    masked: bytes = b""
    sha: str = ""
    future: asyncio.Future | None = None

    @property
    def deadline(self) -> float:
        return self.created + self.timeout

    def recompute(self, masker: Masker) -> None:
        for sid in self.candidates:  # seed overrides from remembered decisions
            if sid not in self.overrides:
                mem = masker.memory.get(self.segs[sid].hash)
                self.overrides[sid] = Decision(set(mem.removed), list(mem.added)) if mem else Decision()
        masker.detect(self.segs, self.overrides)
        masker.check_strictness(self.segs)
        self.masked = masker.build(self.work, self.segs)
        self.sha = hashlib.sha256(self.masked).hexdigest()

    def numbered_spans(self) -> list[dict]:
        """Spans of reviewed segments, numbered 1..n, including unmasked ones."""
        rows = []
        for sid in self.candidates:
            seg = self.segs[sid]
            for sp in seg.spans:
                rows.append((sid, sp, True))
            for sp in self.removed_spans.get(sid, {}).values():
                rows.append((sid, sp, False))
        rows.sort(key=lambda r: (self.candidates.index(r[0]), r[1].start, -r[1].end))
        out, seen = [], set()
        for sid, sp, active in rows:
            k = (sid, sp.start, sp.end)
            if k in seen:
                continue
            seen.add(k)
            out.append({"n": len(out) + 1, "segment": sid, "start": sp.start, "end": sp.end, "type": sp.type,
                        "source": sp.source, "active": active, "text": self.segs[sid].text[sp.start:sp.end]})
        return out

    def view(self, masker: Masker, reveal: bool = True) -> dict:
        segs = []
        for sid in self.candidates:
            s = self.segs[sid]
            # Masked text uses a cloned vault: identical output, mints nothing.
            segs.append({"id": sid, "kind": s.kind, "text": s.text if reveal else None,
                         "masked": apply_spans(s.text, s.spans, masker.vault.clone())})
        spans = self.numbered_spans()
        if not reveal:
            for r in spans:
                r["text"] = None
        return {"id": self.id, "route": self.route, "created": self.created,
                "expires_in": max(0.0, round(self.deadline - time.time(), 1)),
                "segments": segs, "spans": spans, "payload_sha256": self.sha, "payload_bytes": len(self.masked)}


class ReviewQueue:
    def __init__(self, masker: Masker) -> None:
        self.masker = masker
        self.pending: OrderedDict[int, Pending] = OrderedDict()
        self.events = 0  # bumps on every change; the web UI polls it

    def get(self, pid: int | None) -> Pending:
        if pid is None:
            if not self.pending:
                raise ReviewError("nothing is waiting for review")
            return next(iter(self.pending.values()))
        p = self.pending.get(pid)
        if p is None:
            raise ReviewError(f"no pending request #{pid}")
        return p

    async def submit(self, p: Pending, is_disconnected=None) -> bytes:
        loop = asyncio.get_running_loop()
        p.future = loop.create_future()
        p.recompute(self.masker)
        self.pending[p.id] = p
        self.events += 1
        try:
            while True:
                remaining = p.deadline - time.time()
                if remaining <= 0:
                    raise Blocked(f"review of request #{p.id} timed out; nothing was sent (fail closed)")
                try:
                    return await asyncio.wait_for(asyncio.shield(p.future), min(1.0, remaining))
                except asyncio.TimeoutError:
                    if is_disconnected is not None and await is_disconnected():
                        raise Blocked(f"client went away while request #{p.id} was held; nothing was sent")
        finally:
            self.pending.pop(p.id, None)
            if not p.future.done():
                p.future.cancel()
            self.events += 1

    # -- edits ---------------------------------------------------------------
    def toggle(self, pid: int | None, n: int) -> Pending:
        p = self.get(pid)
        row = next((r for r in p.numbered_spans() if r["n"] == n), None)
        if row is None:
            raise ReviewError(f"no span #{n}")
        sid, key = row["segment"], (row["start"], row["end"])
        d = p.overrides[sid]
        if row["source"] == "literal":
            raise ReviewError("placeholder-lookalike escapes cannot be unmasked")
        if row["active"]:
            if row["source"] == "manual":
                d.added = [a for a in d.added if a.key != key]
            else:
                d.removed.add(key)
            p.removed_spans.setdefault(sid, {})[key] = Span(key[0], key[1], row["type"], row["source"])
        else:
            d.removed.discard(key)
            sp = p.removed_spans.get(sid, {}).pop(key, None)
            if sp is not None and sp.source == "manual":
                d.added.append(sp)
        p.recompute(self.masker)
        self.events += 1
        return p

    def add_span(self, pid: int | None, segment: int, start: int, end: int, type_: str = "CUSTOM") -> Pending:
        p = self.get(pid)
        if segment not in p.candidates:
            raise ReviewError(f"segment {segment} is not under review")
        text = p.segs[segment].text
        if not (0 <= start < end <= len(text)):
            raise ReviewError("range out of bounds")
        d = p.overrides[segment]
        d.added.append(Span(start, end, sanitize_type(type_), "manual"))
        d.removed.discard((start, end))
        p.recompute(self.masker)
        self.events += 1
        return p

    def add_text(self, pid: int | None, needle: str, type_: str = "CUSTOM") -> int:
        """Mask every occurrence of `needle` in the reviewed segments."""
        p = self.get(pid)
        if not needle:
            raise ReviewError("empty text")
        count = 0
        for sid in p.candidates:
            i = 0
            while (i := p.segs[sid].text.find(needle, i)) != -1:
                p.overrides[sid].added.append(Span(i, i + len(needle), sanitize_type(type_), "manual"))
                i += len(needle)
                count += 1
        if not count:
            raise ReviewError("text not found in the reviewed segments")
        p.recompute(self.masker)
        self.events += 1
        return count

    def approve(self, pid: int | None, sha: str) -> Pending:
        p = self.get(pid)
        if sha != p.sha:
            raise ReviewError("payload changed since you looked at it; review again (sha mismatch)")
        for sid in p.candidates:
            self.masker.memory[p.segs[sid].hash] = p.overrides[sid]
        p.future.set_result(p.masked)
        return p

    def reject(self, pid: int | None) -> Pending:
        p = self.get(pid)
        p.future.set_exception(Blocked(f"request #{p.id} rejected by reviewer; nothing was sent"))
        return p
