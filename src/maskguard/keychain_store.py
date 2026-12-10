"""Keep each in-app session's vault in the macOS login Keychain, so a restart
of the maskguard process (crash, reboot, idle exit) doesn't lose the values.

* Items are generic passwords, service "maskguard-session", account
  "<session id>.<n>".  The Keychain encrypts them at rest and only this user can
  read them; macOS lets the `security` tool that created them read them back.
* Values never appear on a command line (other processes can see those): they go
  through `security -i` on standard input.  That input is read in lines of about
  4 KB, so the vault (JSON, base64) is split into pieces of CHUNK characters.
* An index file (~/.maskguard/sessions.json, mode 0600) records which sessions
  have stored values and when, never the values, so old ones can be deleted.

Standard library only.  On systems without the `security` tool, `available()`
is False and values stay in memory only.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

SERVICE = os.environ.get("MASKGUARD_KEYCHAIN_SERVICE", "maskguard-session")
LABEL = "maskguard session values"
CHUNK = 3500
_SID_RE = re.compile(r"[A-Za-z0-9-]{1,64}")


class StoreError(Exception):
    pass


def available() -> bool:
    return sys.platform == "darwin" and shutil.which("security") is not None


def _account(sid: str) -> str:
    return sid if _SID_RE.fullmatch(sid) else hashlib.sha256(sid.encode()).hexdigest()[:32]


def _run_interactive(commands: list[str], check: bool = True) -> None:
    if not commands:
        return
    script = "".join(c + "\n" for c in commands)
    r = subprocess.run(["security", "-i"], input=script.encode(), capture_output=True, timeout=20)
    if check and r.returncode != 0:
        raise StoreError(f"security exited {r.returncode}")


def _read(account: str) -> str | None:
    r = subprocess.run(["security", "find-generic-password", "-a", account, "-s", SERVICE, "-w"],
                       capture_output=True, timeout=10)
    if r.returncode == 44:  # not found
        return None
    if r.returncode != 0:
        raise StoreError(f"security exited {r.returncode}")
    return r.stdout.decode().strip()


class Store:
    def __init__(self, home: Path) -> None:
        self.index_path = home / "sessions.json"

    # -- index (no values in it) ------------------------------------------
    def _index(self) -> dict:
        try:
            return json.loads(self.index_path.read_text())
        except (OSError, ValueError):
            return {}

    def _write_index(self, idx: dict) -> None:
        tmp = self.index_path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(idx, f)
        os.replace(tmp, self.index_path)

    # -- items --------------------------------------------------------------
    def save(self, sid: str, data: bytes) -> None:
        acct = _account(sid)
        b64 = base64.b64encode(data).decode()
        parts = [b64[i:i + CHUNK] for i in range(0, len(b64), CHUNK)] or [""]
        parts[0] = f"{len(parts)}:{parts[0]}"
        idx = self._index()
        old = idx.get(sid, {}).get("chunks", 0)
        _run_interactive([f'add-generic-password -U -a {acct}.{i} -s {SERVICE} -l "{LABEL}" -w {p}'
                          for i, p in enumerate(parts)])
        _run_interactive([f"delete-generic-password -a {acct}.{i} -s {SERVICE}"
                          for i in range(len(parts), old)], check=False)
        # check what was stored: a write that the Keychain cut short must not pass silently
        head = _read(f"{acct}.0")
        if head != parts[0]:
            raise StoreError("Keychain write could not be verified")
        idx[sid] = {"saved": int(time.time()), "chunks": len(parts)}
        self._write_index(idx)

    def load(self, sid: str) -> bytes | None:
        acct = _account(sid)
        head = _read(f"{acct}.0")
        if head is None:
            return None
        n_str, _, first = head.partition(":")
        n = int(n_str)
        parts = [first]
        for i in range(1, n):
            p = _read(f"{acct}.{i}")
            if p is None:
                raise StoreError("stored values are incomplete")
            parts.append(p)
        return base64.b64decode("".join(parts))

    def delete(self, sid: str) -> None:
        acct = _account(sid)
        idx = self._index()
        n = max(idx.get(sid, {}).get("chunks", 0), 1)
        # also sweep a few extra in case the index is behind
        _run_interactive([f"delete-generic-password -a {acct}.{i} -s {SERVICE}" for i in range(n + 2)], check=False)
        if sid in idx:
            del idx[sid]
            self._write_index(idx)

    def sessions(self) -> dict:
        return self._index()

    def purge(self, keep_days: float) -> int:
        cutoff = time.time() - keep_days * 86400
        old = [sid for sid, meta in self._index().items() if meta.get("saved", 0) < cutoff]
        for sid in old:
            self.delete(sid)
        return len(old)
