"""Detector engine: runs the enabled detectors in configured order, applies
the allowlist, and resolves overlaps (longest match wins)."""
from __future__ import annotations

import hashlib
import re
from collections import OrderedDict

from .. import placeholder as ph
from ..config import DETECTORS, Config
from ..vault import CODE_WORDS, Vault, is_trivial
from . import more, patterns, tables
from .base import Span, resolve

ORDER = {name: i for i, name in enumerate(DETECTORS)}
ORDER["manual"] = -1
ORDER["memory"] = -1


class Engine:
    def __init__(self, cfg: Config, vault: Vault) -> None:
        self.cfg = cfg
        self.vault = vault
        self._cache: OrderedDict[tuple[str, int], list[Span]] = OrderedDict()
        self._dict_re: re.Pattern | None = None
        self._dict_ver = -1
        self._ner = None

    # -- static detectors (cacheable by text + config version) ---------------
    def _dictionary_re(self) -> re.Pattern | None:
        if self._dict_ver != self.cfg.version:
            terms = sorted(self.cfg.terms, key=len, reverse=True)
            parts = []
            for t in terms:
                e = re.escape(t)
                if t[0].isalnum() or t[0] == "_":
                    e = r"(?<!\w)" + e
                if t[-1].isalnum() or t[-1] == "_":
                    e += r"(?!\w)"
                parts.append(e)
            self._dict_re = re.compile("|".join(parts), re.IGNORECASE) if parts else None
            self._lower_terms = {t.lower(): ty for t, ty in self.cfg.terms.items()}
            self._dict_ver = self.cfg.version
        return self._dict_re

    def _static(self, text: str) -> list[Span]:
        key = (hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest(), self.cfg.version)
        hit = self._cache.get(key)
        if hit is not None:
            self._cache.move_to_end(key)
            return hit
        on = self.cfg.detectors
        out: list[Span] = []
        # Always on (not configurable): required for spoof-proof unmasking.
        out += [Span(m.start(), m.end(), "LITERAL", "literal") for m in ph.TOLERANT_RE.finditer(text)]
        for name, fn in {**patterns.REGEX_DETECTORS, **more.MORE_DETECTORS}.items():
            if on.get(name):
                out += [Span(s, e, t, name) for s, e, t in fn(text)]
        if on.get("fields"):
            out += [Span(s, e, t, "fields") for s, e, t in tables.find(text) if t != "PERSON" or on.get("people")]
        if on.get("entropy"):
            out += [Span(s, e, t, "entropy") for s, e, t in
                    patterns.entropy(text, self.cfg.entropy_min_length, self.cfg.entropy_threshold)]
        if on.get("dictionary"):
            r = self._dictionary_re()
            if r is not None:
                out += [Span(m.start(), m.end(), self._lower_terms.get(m.group().lower(), "CUSTOM"), "dictionary")
                        for m in r.finditer(text)]
        out = [s for s in out if s.source in ("literal", "dictionary") or not (
            is_trivial(text[s.start:s.end]) or s.type == "PERSON" and text[s.start:s.end].lower() in CODE_WORDS)]
        self._cache[key] = out
        if len(self._cache) > 4096:
            self._cache.popitem(last=False)
        return out

    def ner_applies(self, kind: str) -> bool:
        scope = self.cfg.ner_scope
        return bool(self.cfg.detectors.get("ner")) and ("all" in scope or kind in scope)

    def _ner_spans(self, text: str) -> list[Span]:
        from . import ner

        key = ("ner:" + hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest(), self.cfg.version)
        hit = self._cache.get(key)
        if hit is not None:
            self._cache.move_to_end(key)
            return hit
        if self._ner is None:
            self._ner = ner.load(self.cfg.ner_model)
        out = [Span(s, e, t, "ner") for s, e, t in ner.detect(self._ner, text)]
        self._cache[key] = out
        return out

    def candidates(self, text: str, kind: str = "user_text") -> list[Span]:
        out = list(self._static(text))
        if self.ner_applies(kind):
            out += self._ner_spans(text)
        if self.cfg.detectors.get("known", True):
            self.vault.notice_sites(text)
            r = self.vault.known_values_regex()
            if r is not None:
                out += [Span(m.start(), m.end(), self.vault.type_of(m.group()) or "CUSTOM", "known")
                        for m in r.finditer(text)]
        allow = self.cfg.allow
        if allow:
            out = [s for s in out if s.source == "literal" or text[s.start:s.end].lower() not in allow]
        return out

    def detect(self, text: str, extra: list[Span] = (), removed: set[tuple[int, int]] = frozenset(),
               kind: str = "user_text") -> list[Span]:
        """Final non-overlapping spans.  `extra` are manual spans; `removed`
        are (start, end) keys the user unmasked (literal spans can't be removed)."""
        if not text:
            return []
        c = [s for s in self.candidates(text, kind) if s.source == "literal" or s.key not in removed]
        return resolve(c + list(extra), ORDER)
