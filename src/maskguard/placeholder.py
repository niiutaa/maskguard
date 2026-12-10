"""Placeholder grammar: <<TYPE_N>>.

TYPE is uppercase letters with single underscores (no digits), N is a decimal
counter.  The *tolerant* pattern below also accepts case changes and stray
spaces/tabs that a model may introduce.

Invariant used for round-trip safety: the exact same tolerant pattern is used
(a) to find placeholders when unmasking, and (b) by the LITERAL detector to
mask any placeholder-lookalike already present in user input.  Therefore every
placeholder-looking string in an outgoing payload was minted by us, and
unmasking can never be spoofed by input text.
"""
from __future__ import annotations

import re

_WS = r"[ \t]*"
TOLERANT_RE = re.compile(
    r"<<" + _WS + r"([A-Za-z]+(?:" + _WS + r"_" + _WS + r"[A-Za-z]+)*)" + _WS + r"_" + _WS + r"(\d{1,9})" + _WS + r">>"
)
STRICT_RE = re.compile(r"<<([A-Z]+(?:_[A-Z]+)*)_([1-9]\d*)>>")

# Superset of "prefix of a tolerant placeholder" used by the streaming buffer.
PREFIX_RE = re.compile(r"<(?:<[ \tA-Za-z0-9_]*>?)?")
MAX_PLACEHOLDER_LEN = 64

_TYPE_CLEAN = re.compile(r"[^A-Z_]")


def sanitize_type(t: str) -> str:
    t = _TYPE_CLEAN.sub("", t.upper().replace("-", "_").replace(" ", "_"))
    t = re.sub(r"_+", "_", t).strip("_")
    return t or "CUSTOM"


def make(type_: str, n: int) -> str:
    return f"<<{type_}_{n}>>"


def canonical(m: re.Match) -> str:
    t = re.sub(r"[ \t]", "", m.group(1)).upper()
    return f"<<{t}_{int(m.group(2))}>>"


def is_viable_prefix(s: str) -> bool:
    return len(s) <= MAX_PLACEHOLDER_LEN and PREFIX_RE.fullmatch(s) is not None
