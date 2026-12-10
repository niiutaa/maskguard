from __future__ import annotations

import bisect
from dataclasses import dataclass


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    type: str
    source: str  # detector name, "manual", or "memory"

    @property
    def key(self) -> tuple[int, int]:
        return (self.start, self.end)

    def text(self, s: str) -> str:
        return s[self.start:self.end]


def overlaps(a: Span, b: Span) -> bool:
    return a.start < b.end and b.start < a.end


def resolve(spans: list[Span], order: dict[str, int]) -> list[Span]:
    """Pick non-overlapping spans.  Literal placeholder lookalikes always win
    (keeps the round-trip invariant), then manual spans, then the longest
    match, then detector order."""

    def rank(s: Span):
        tier = 0 if s.source == "literal" else 1 if s.source == "manual" else 2
        return (tier, -(s.end - s.start), order.get(s.source, 99), s.start)

    chosen: list[Span] = []  # kept sorted by start, non-overlapping
    starts: list[int] = []
    for s in sorted((s for s in spans if s.end > s.start), key=rank):
        i = bisect.bisect_left(starts, s.start)
        if i > 0 and chosen[i - 1].end > s.start:
            continue
        if i < len(chosen) and chosen[i].start < s.end:
            continue
        chosen.insert(i, s)
        starts.insert(i, s.start)
    return chosen
