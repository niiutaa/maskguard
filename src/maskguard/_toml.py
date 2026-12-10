"""Minimal TOML reader, used only when the standard library has no tomllib
(Python < 3.11).  It supports the subset maskguard's own files use: comments,
[tables], and values that are strings, integers, floats, booleans, arrays
(over several lines too) and inline tables.  Anything else raises ValueError,
so a config it can't read is never silently misread."""
from __future__ import annotations

import json
import re

_KEY = re.compile(r"[A-Za-z0-9_-]+|\"(?:[^\"\\]|\\.)*\"")
_NUM = re.compile(r"[+-]?(?:\d[\d_]*)(?:\.\d[\d_]*)?(?:[eE][+-]?\d+)?")
_ESC = {"b": "\b", "t": "\t", "n": "\n", "f": "\f", "r": "\r", '"': '"', "\\": "\\"}


class _P:
    def __init__(self, s: str) -> None:
        self.s, self.i = s, 0

    def err(self, msg: str) -> ValueError:
        line = self.s.count("\n", 0, self.i) + 1
        return ValueError(f"TOML: {msg} (line {line})")

    def ws(self, newlines: bool = False) -> None:
        while self.i < len(self.s):
            c = self.s[self.i]
            if c in " \t\r" or (newlines and c == "\n"):
                self.i += 1
            elif c == "#":
                while self.i < len(self.s) and self.s[self.i] != "\n":
                    self.i += 1
            else:
                break

    def key(self) -> str:
        m = _KEY.match(self.s, self.i)
        if not m:
            raise self.err("expected a key")
        self.i = m.end()
        k = m.group()
        return json.loads(k) if k.startswith('"') else k

    def string(self) -> str:
        q = self.s[self.i]
        self.i += 1
        out = []
        while True:
            if self.i >= len(self.s) or self.s[self.i] == "\n":
                raise self.err("unterminated string")
            c = self.s[self.i]
            self.i += 1
            if c == q:
                return "".join(out)
            if c == "\\" and q == '"':
                e = self.s[self.i]
                self.i += 1
                if e in _ESC:
                    out.append(_ESC[e])
                elif e in "uU":
                    n = 4 if e == "u" else 8
                    out.append(chr(int(self.s[self.i:self.i + n], 16)))
                    self.i += n
                else:
                    raise self.err(f"bad escape \\{e}")
            else:
                out.append(c)

    def value(self):
        c = self.s[self.i:self.i + 1]
        if c in ('"', "'"):
            if self.s.startswith(c * 3, self.i):
                raise self.err("multi-line strings are not supported")
            return self.string()
        if c == "[":
            self.i += 1
            arr = []
            while True:
                self.ws(True)
                if self.s[self.i:self.i + 1] == "]":
                    self.i += 1
                    return arr
                arr.append(self.value())
                self.ws(True)
                if self.s[self.i:self.i + 1] == ",":
                    self.i += 1
                elif self.s[self.i:self.i + 1] != "]":
                    raise self.err("expected , or ] in array")
        if c == "{":
            self.i += 1
            tbl = {}
            self.ws()
            if self.s[self.i:self.i + 1] == "}":
                self.i += 1
                return tbl
            while True:
                self.ws()
                k = self.key()
                self.ws()
                if self.s[self.i:self.i + 1] != "=":
                    raise self.err("expected = in inline table")
                self.i += 1
                self.ws()
                tbl[k] = self.value()
                self.ws()
                c2 = self.s[self.i:self.i + 1]
                self.i += 1
                if c2 == "}":
                    return tbl
                if c2 != ",":
                    raise self.err("expected , or } in inline table")
        for word, val in (("true", True), ("false", False)):
            if self.s.startswith(word, self.i):
                self.i += len(word)
                return val
        m = _NUM.match(self.s, self.i)
        if m and m.group():
            self.i = m.end()
            t = m.group().replace("_", "")
            return float(t) if any(ch in t for ch in ".eE") else int(t)
        raise self.err("unsupported value")


def loads(s: str) -> dict:
    p = _P(s)
    root: dict = {}
    cur = root
    while True:
        p.ws(True)
        if p.i >= len(s):
            return root
        if s[p.i] == "[":
            if s.startswith("[[", p.i):
                raise p.err("arrays of tables are not supported")
            p.i += 1
            p.ws()
            cur = root
            while True:
                k = p.key()
                cur = cur.setdefault(k, {})
                p.ws()
                if s[p.i:p.i + 1] == ".":
                    p.i += 1
                    p.ws()
                    continue
                break
            if s[p.i:p.i + 1] != "]":
                raise p.err("expected ]")
            p.i += 1
        else:
            k = p.key()
            p.ws()
            if s[p.i:p.i + 1] != "=":
                raise p.err("expected =")
            p.i += 1
            p.ws()
            if k in cur:
                raise p.err(f"duplicate key {k!r}")
            cur[k] = p.value()
        p.ws()
        if p.i < len(s) and s[p.i] != "\n":
            raise p.err("expected end of line")
