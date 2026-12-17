"""Placeholder <-> value mapping.

In memory by default.  Optional encrypted persistence (Fernet, needs the
`cryptography` extra) with the key held in the OS keychain.  Real values are
never logged and never leave the process except back to the local client.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import sys
import threading
from collections import Counter
from pathlib import Path

from . import placeholder as ph


CHAT_FIRST = 1001  # Claude chat numbers from here, so <<EMAIL_1001>> can't be mistaken for a Code session's <<EMAIL_1>>
FILES_FIRST = 50001  # and files Claude opens through the lite plugin from here

HANDOFF_FIRST = 900_000_000  # values passed to another session: a random number from here, so that no text can guess one

APP_SESSION = re.compile(r"local_[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def is_trivial(value: str) -> bool:
    """Never private: bare punctuation, such as a comma, which would garble everything; and the Claude app's own name for a
    session ("local_" and a UUID), which opens nothing, and which the app adds to the user's messages by itself."""
    return (len(value) < 6 and not any(c.isalnum() for c in value)) or bool(APP_SESSION.fullmatch(value))


class Vault:
    def __init__(self, first: int = 1) -> None:
        self._first = first
        self._lock = threading.RLock()
        self._by_value: dict[str, str] = {}
        self._by_ph: dict[str, str] = {}
        self._counters: Counter[str] = Counter()
        self.version = 0
        self.tolerant_hits = 0  # model altered a placeholder (case/space)
        self.unknown_hits = 0  # model emitted a placeholder we never minted
        self._known_re: re.Pattern | None = None
        self._known_ver = -1
        self.figures = None  # business mode: figures.Figures

    # -- minting -----------------------------------------------------------
    def placeholder_for(self, value: str, type_: str) -> str:
        with self._lock:
            p = self._by_value.get(value)
            if p is not None:
                return p
            t = ph.sanitize_type(type_)
            self._counters[t] = max(self._counters[t] + 1, self._first)
            p = ph.make(t, self._counters[t])
            while p in self._by_ph:  # only possible after a restore
                self._counters[t] += 1
                p = ph.make(t, self._counters[t])
            self._by_value[value] = p
            self._by_ph[p] = value
            self.version += 1
            return p

    def lookup(self, placeholder: str) -> str | None:
        v = self._by_ph.get(placeholder)
        return self.figures.shown(placeholder) if v is None and self.figures else v

    def handoff_for(self, value: str, type_: str) -> str:
        """A placeholder that another session can resolve (State.hand_off)."""
        with self._lock:
            p = self._by_value.get(value)
            while p is None or self._by_ph.get(p, value) != value:
                p = ph.make(ph.sanitize_type(type_), HANDOFF_FIRST + secrets.randbelow(HANDOFF_FIRST // 10))
            if value not in self._by_value:
                self.adopt(p, value)
            return p

    def adopt(self, placeholder: str, value: str) -> None:
        with self._lock:
            self._by_ph[placeholder] = value
            self._by_value.setdefault(value, placeholder)
            self.version += 1

    def drop(self, values) -> None:
        with self._lock:
            values = set(values)
            self._by_ph = {p: v for p, v in self._by_ph.items() if v not in values}
            self._by_value = {v: p for v, p in self._by_value.items() if v not in values}
            self.version += 1

    def own_value(self, placeholder: str) -> str | None:
        """Like lookup, without business mode's amounts."""
        return self._by_ph.get(placeholder)

    def type_of(self, value: str) -> str | None:
        p = self._by_value.get(value)
        return ph.STRICT_RE.fullmatch(p).group(1) if p else None

    def __len__(self) -> int:
        return len(self._by_ph)

    def summary(self) -> dict[str, int]:
        """Placeholder types and counts only; never values."""
        c: Counter[str] = Counter()
        for p in self._by_ph:
            c[ph.STRICT_RE.fullmatch(p).group(1)] += 1
        return dict(sorted(c.items()))

    def items(self) -> list[tuple[str, str]]:
        return sorted(self._by_ph.items())

    def known_values_regex(self) -> re.Pattern | None:
        """Regex matching every stored value (longest first, word-bounded)."""
        with self._lock:
            if self._known_ver == self.version:
                return self._known_re
            vals = sorted((v for v in self._by_value if not is_trivial(v)), key=len, reverse=True)
            if not vals:
                self._known_re = None
            else:
                parts = []
                for v in vals:
                    e = re.escape(v)
                    if v[0].isalnum() or v[0] == "_":
                        e = r"(?<![\w])" + e
                    if v[-1].isalnum() or v[-1] == "_":
                        e = e + r"(?![\w])"
                    parts.append(e)
                self._known_re = re.compile("|".join(parts))
            self._known_ver = self.version
            return self._known_re

    # -- unmasking ---------------------------------------------------------
    def unmask(self, text: str, json_escape: bool = False) -> str:
        if self.figures is not None:
            text = self.figures.restore(text)
        if "<" not in text:
            return text

        def repl(m: re.Match) -> str:
            canon = ph.canonical(m)
            v = self.lookup(canon)
            if v is None:
                self.unknown_hits += 1
                return m.group(0)
            if m.group(0) != canon:
                self.tolerant_hits += 1
            return json.dumps(v, ensure_ascii=False)[1:-1] if json_escape else v

        return ph.TOLERANT_RE.sub(repl, text)

    def unmask_obj(self, obj):
        """Recursively unmask every string (keys included) in a JSON value."""
        if isinstance(obj, str):
            return self.unmask(obj)
        if isinstance(obj, list):
            return [self.unmask_obj(x) for x in obj]
        if isinstance(obj, dict):
            return {self.unmask(k): self.unmask_obj(v) for k, v in obj.items()}
        return obj

    def clone(self) -> "Vault":
        """Throwaway copy for dry runs (/preview) so they mint nothing."""
        v = Vault(self._first)
        v._by_value, v._by_ph, v._counters = dict(self._by_value), dict(self._by_ph), Counter(self._counters)
        v.figures = self.figures.clone() if self.figures else None
        return v

    # -- persistence -------------------------------------------------------
    def to_json(self) -> bytes:
        d = {"map": self._by_ph, "counters": dict(self._counters)}
        if self.figures is not None:
            d["figures"] = self.figures.to_json()
        return json.dumps(d).encode()

    def load_json(self, data: bytes) -> None:
        d = json.loads(data)
        with self._lock:
            for p, v in d["map"].items():
                self._by_ph[p] = v
                self._by_value[v] = p
            self._counters.update(d.get("counters", {}))
            if "figures" in d:
                from .figures import Figures
                self.figures = Figures.from_json(d["figures"])
            self.version += 1


# ---------------------------------------------------------------------------
# Encrypted persistence
KEYCHAIN_SERVICE = "maskguard-vault"


def keychain_key() -> bytes:
    """Fetch (or create) the vault key from the OS keychain."""
    from cryptography.fernet import Fernet  # optional dependency

    if sys.platform == "darwin":
        r = subprocess.run(
            ["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", "vault", "-w"],
            capture_output=True, text=True,
        )
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip().encode()
        key = Fernet.generate_key()
        subprocess.run(
            ["security", "add-generic-password", "-s", KEYCHAIN_SERVICE, "-a", "vault", "-w", key.decode(), "-U"],
            check=True, capture_output=True,
        )
        return key
    import keyring  # optional dependency on other platforms

    k = keyring.get_password(KEYCHAIN_SERVICE, "vault")
    if not k:
        k = Fernet.generate_key().decode()
        keyring.set_password(KEYCHAIN_SERVICE, "vault", k)
    return k.encode()


def save_encrypted(vault: Vault, path: Path, key: bytes) -> None:
    from cryptography.fernet import Fernet

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{secrets.token_hex(4)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(Fernet(key).encrypt(vault.to_json()))
    os.replace(tmp, path)


def load_encrypted(vault: Vault, path: Path, key: bytes) -> None:
    from cryptography.fernet import Fernet

    if path.exists():
        vault.load_json(Fernet(key).decrypt(path.read_bytes()))
