"""In-app mode: a small local process that the Claude Code hooks talk to.

It keeps one vault (real value <-> placeholder) per Claude Code session, in
memory only, and does the masking and unmasking for the hooks.  It listens on
a Unix socket inside ~/.maskguard (folder mode 0700, socket mode 0600): no
network port, nothing reachable from other users or other machines.

Protocol: one JSON request line in, one JSON response line out.
Standard library only; runs on Python 3.9+.

Run: python -m maskguard.inapp   (the hooks start it on demand)
"""
from __future__ import annotations

import base64
import bisect
import json
import os
import re
import socket
import socketserver
import sys
import threading
import time
from pathlib import Path

from . import config as config_mod
from . import keychain_store
from . import figures as fig
from . import placeholder as ph
from .detectors import ORDER, Engine
from .detectors.base import Span, resolve
from .filemask import CHAT_SESSION, FILES_SESSION
from .vault import CHAT_FIRST, FILES_FIRST, HANDOFF_FIRST, Vault

IDLE_EXIT_SECONDS = 24 * 3600
MAX_REQUEST = 32 * 1024 * 1024


def socket_path(home: Path | None = None) -> Path:
    """~/.maskguard/inapp.sock, or a private short path when that is too long for
    a Unix socket (macOS allows ~104 bytes).  Must match hooks/guard.py."""
    home = home or config_mod.home()
    p = home / "inapp.sock"
    if len(str(p).encode()) < 100:
        return p
    import hashlib
    import tempfile
    d = Path(tempfile.gettempdir()) / f"maskguard-{os.getuid()}"
    d.mkdir(mode=0o700, exist_ok=True)
    st = d.stat()
    if st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise PermissionError(f"{d} is not private")
    return d / (hashlib.sha256(str(home).encode()).hexdigest()[:16] + ".sock")


def is_picture(v) -> bool:
    """Base64 of a PNG, JPEG, GIF or WebP file. Rules for secrets would hit such data at random and break the picture."""
    if not isinstance(v, str) or not v.startswith(("iVBORw0KGgo", "/9j/", "R0lGOD", "UklGR")):
        return False
    try:
        raw = base64.b64decode(v, validate=True)  # anything but pure base64 is text, and gets masked
    except ValueError:
        return False
    return (raw.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a"))
            or raw[:4] == b"RIFF" and raw[8:12] == b"WEBP")


class Session:
    def __init__(self, cfg, first: int = 1) -> None:
        self.vault = Vault(first)
        self.engine = Engine(cfg, self.vault)
        self.used = time.time()
        self.saved_version = 0
        self.stats = {"prompts_blocked": 0, "tool_outputs_masked": 0, "tool_inputs_restored": 0,
                      "values_masked": 0}


HANDOFF_SESSION = "handoff"  # values that one session passed to another


class BusinessLost(Exception):
    """Business mode was used in this session, but its secret number is gone."""


class State:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.sessions: dict[str, Session] = {}
        self.cfg = None
        self._mtimes = None
        self.last_request = time.time()
        self.store_error = ""
        self.fences: dict[tuple[str, str], str] = {}
        self.real_calls: set[str] = set()  # commands that were given real amounts
        self.reload()
        self.store = (keychain_store.Store(config_mod.home())
                      if self.cfg.vault_keychain and keychain_store.available() else None)

    def log(self, msg: str) -> None:
        sys.stderr.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")  # never values
        sys.stderr.flush()

    def persist(self, sid: str, s: Session) -> None:
        if self.store is None or s.vault.version == s.saved_version:
            return
        try:
            self.store.save(sid, s.vault.to_json())
            s.saved_version = s.vault.version
            self.store_error = ""
        except Exception as e:  # keep working from memory
            self.store_error = f"{type(e).__name__}: {e}"
            self.log(f"keychain save failed: {self.store_error}")

    def all_saved(self) -> bool:
        """True when nothing would be lost if this process stopped now."""
        with self.lock:
            return all(s.vault.version == s.saved_version or not (len(s.vault) or s.vault.figures) for s in self.sessions.values()) and (
                self.store is not None or not any(len(s.vault) or s.vault.figures for s in self.sessions.values()))

    def purge_old(self) -> None:
        if self.store is None:
            return
        try:
            with self.lock:
                n = self.store.purge(self.cfg.vault_keep_days)
            if n:
                self.log(f"deleted stored values of {n} old session(s)")
        except Exception as e:
            self.log(f"keychain purge failed: {type(e).__name__}")

    def _config_mtimes(self):
        h = config_mod.home()
        out = []
        for name in ("config.toml", "dictionary.toml"):
            try:
                out.append((h / name).stat().st_mtime_ns)
            except OSError:
                out.append(None)
        return tuple(out)

    def reload(self) -> None:
        m = self._config_mtimes()
        if m == self._mtimes and self.cfg is not None:
            return
        self.cfg = config_mod.load()
        self._mtimes = m
        for s in self.sessions.values():  # engines cache by config; rebuild them
            s.engine = Engine(self.cfg, s.vault)

    def session(self, sid: str) -> Session:
        if not sid:
            raise ValueError("missing session id")
        s = self.sessions.get(sid)
        if s is None:
            s = self.sessions[sid] = Session(self.cfg, {CHAT_SESSION: CHAT_FIRST, FILES_SESSION: FILES_FIRST}.get(sid, 1))
            if self.store is not None:  # values from before a restart
                try:
                    data = self.store.load(sid)
                    if data:
                        s.vault.load_json(data)
                        s.saved_version = s.vault.version
                        self.log(f"restored {len(s.vault)} stored value(s) for a session")
                except Exception as e:
                    self.store_error = f"{type(e).__name__}: {e}"
                    self.log(f"keychain load failed: {self.store_error}")
        s.used = time.time()
        return s

    # -- masking -----------------------------------------------------------
    def spans(self, s: Session, text: str, kind: str):
        # In-app mode does not escape placeholder-shaped text (it is not
        # personal data, and the user re-sends prompts that contain them).
        return [sp for sp in s.engine.detect(text, kind=kind) if sp.source != "literal"]

    def business_spans(self, spans: list[Span], text: str, figures: fig.Figures, how: dict) -> list[Span]:
        """Adds the company's name and the money amounts.  An amount inside a hidden value stays hidden with it."""
        if not how.get("code"):
            for n in fig.company_names(text):
                figures.names.setdefault(n)
            spans = resolve(spans + [Span(a, b, "ORGANIZATION", "business") for a, b in fig.name_spans(list(figures.names), text)]
                            + [Span(*m.span(), "AMOUNT", "business") for m in fig.WORDS_RE.finditer(text)], {**ORDER, "business": 99})
        spans.sort(key=lambda sp: sp.start)
        starts, dropped, amounts = [sp.start for sp in spans], set(), []
        for a, b, label in figures.find(text, how.get("code", False), how.get("every", False)):
            i, over = bisect.bisect_left(starts, b) - 1, []
            while i >= 0 and spans[i].end > a:
                over.append(spans[i])
                i -= 1
            # a salary is hidden, but "operating income" is the company's
            if over and not (all(sp.type in ("SALARY", "AMOUNT") for sp in over)
                             and fig.COMPANY.search(label) and not fig.PERSONAL.search(label)):
                continue
            dropped.update(sp.start for sp in over)
            amounts.append(Span(a, b, fig.MARK, "business"))
        return sorted([sp for sp in spans if sp.start not in dropped] + amounts, key=lambda sp: sp.start)

    def mask_text(self, s: Session, text: str, kind: str, vault: Vault | None = None, how: dict | None = None):
        vault = vault or s.vault
        spans = self.spans(s, text, kind)
        if vault.figures is not None and vault.figures.on and (how is None or not how.get("public")):
            spans = self.business_spans(spans, text, vault.figures, how or {})
        out, last, items = [], 0, []
        for sp in spans:
            value = text[sp.start:sp.end]
            if sp.type == fig.MARK:
                at = max(last, vault.figures.start(text, sp.start))
                n = len(vault.figures.issued)
                shown = text[at:sp.start] + vault.figures.disguise(value)
                vault.version += len(vault.figures.issued) != n
                out += [text[last:at], fig.MARK, shown]
                last = sp.end
                items.append({"value": text[at:sp.end], "placeholder": fig.MARK + shown, "type": "FIGURE"})
                continue
            p = vault.placeholder_for(value, sp.type)
            out.append(text[last:sp.start])
            out.append(p)
            last = sp.end
            items.append({"value": value, "placeholder": p, "type": ph.STRICT_RE.fullmatch(p).group(1)})
        out.append(text[last:])
        return "".join(out), items

    def mask_obj(self, s: Session, obj, kind: str = "tool_result", how: dict | None = None):
        """Mask every string leaf (not dict keys).  Returns (obj, count)."""
        count = 0

        def walk(o):
            nonlocal count
            if isinstance(o, str):
                masked, items = self.mask_text(s, o, kind, how=how)
                count += len(items)
                return masked
            if isinstance(o, list):
                return [walk(x) for x in o]
            if isinstance(o, dict):
                return {k: v if k in ("data", "base64") and is_picture(v) else walk(v) for k, v in o.items()}
            return o

        return walk(obj), count

    # -- passing values to another session ----------------------------------
    def hand_off(self, s: Session, obj):
        """Text for another session: Claude reads it there, where this session's placeholders mean nothing and real values
        would be stopped with nobody there to press Enter.  Each gets a number that only the hook of that session resolves."""
        shared = self.session(HANDOFF_SESSION)

        def repl(m: re.Match) -> str:
            c = ph.canonical(m)
            v = s.vault.own_value(c)
            return m.group() if v is None else shared.vault.handoff_for(v, c[2:].rsplit("_", 1)[0])

        out = walk_strings(obj, lambda t: ph.TOLERANT_RE.sub(repl, t))
        self.persist(HANDOFF_SESSION, shared)
        return out

    def receive(self, sid: str, s: Session, text: str) -> None:
        """Values handed to this session.  Only from its prompts: a web page or a file can't claim one."""
        found = {c for m in ph.TOLERANT_RE.finditer(text) if int(m.group(2)) >= HANDOFF_FIRST
                 and s.vault.own_value(c := ph.canonical(m)) is None}
        if not found:
            return
        shared = self.session(HANDOFF_SESSION).vault
        for c in found:
            v = shared.own_value(c)
            if v is not None:
                s.vault.adopt(c, v)
        self.persist(sid, s)

    def unknown_placeholders(self, s: Session, obj) -> list[str]:
        found = set()

        def walk(o):
            if isinstance(o, str):
                for m in ph.TOLERANT_RE.finditer(o):
                    c = ph.canonical(m)
                    if s.vault.lookup(c) is None:
                        found.add(c)
            elif isinstance(o, list):
                for x in o:
                    walk(x)
            elif isinstance(o, dict):
                for x in o.values():
                    walk(x)

        walk(obj)
        return sorted(found)

    @staticmethod
    def how(req: dict) -> dict:
        """What kind of text a tool returned, for business mode."""
        tool, given = req.get("tool") or "", req.get("input") or {}
        if not isinstance(given, dict):
            return {}
        if tool in ("WebSearch", "WebFetch"):
            return {"public": True}  # amounts from the web are not the user's
        command = str(given.get("command") or "")
        return {"code": bool(fig.CODE_EXT.search(str(given.get("file_path") or given.get("path") or ""))),
                "every": bool(command and fig.RUNS.search(command) and fig.DATA_FILE.search(command))}

    # -- requests ----------------------------------------------------------
    def handle(self, req: dict) -> dict:
        op = req.get("op")
        with self.lock:
            self.last_request = time.time()
            if op == "ping":
                return {"ok": True, "service": "maskguard-inapp", "pid": os.getpid()}
            self.reload()
            if op == "status":
                sid = req.get("session", "")
                s = self.session(sid) if sid else None
                return {"ok": True, "sessions": len(self.sessions),
                        "storage": ("keychain" if self.store else "memory"), "keep_days": self.cfg.vault_keep_days,
                        "stored_sessions": len(self.store.sessions()) if self.store else 0,
                        "store_error": self.store_error,
                        "this_session": {"vault": s.vault.summary(), **s.stats} if s else None,
                        "detectors_on": sorted(k for k, v in self.cfg.detectors.items() if v and k != "literal")}
            if op == "end":
                sid = req.get("session", "")
                self.sessions.pop(sid, None)
                if self.store is not None and self.cfg.vault_keep_days <= 0:
                    self.store.delete(sid)
                return {"ok": True}
            if op == "forget":
                sids = (list(set(self.sessions) | set(self.store.sessions() if self.store else {}))
                        if req.get("all") else [req.get("session", "")])
                if not req.get("all") and sids[0]:  # also what this session passed on
                    given = [v for _, v in self.session(sids[0]).vault.items()]
                    shared = self.session(HANDOFF_SESSION)
                    if given and len(shared.vault):
                        shared.vault.drop(given)
                        self.persist(HANDOFF_SESSION, shared)
                for sid in sids:
                    self.sessions.pop(sid, None)
                    if self.store is not None:
                        self.store.delete(sid)
                return {"ok": True, "forgotten": len(sids)}
            if op in ("add_term", "allow"):
                if op == "add_term":
                    config_mod.persist_dictionary(add_term=(req["term"], req.get("type") or "CUSTOM"))
                else:
                    config_mod.persist_dictionary(allow=req["term"])
                self.reload()
                return {"ok": True}
            s = self.session(req.get("session", ""))
            if req.get("business") and s.vault.figures is None:
                raise BusinessLost
            if op == "business":
                if req.get("on") is not None:
                    if req["on"] and s.vault.figures is None:
                        s.vault.figures = fig.Figures()
                    if s.vault.figures is not None:
                        s.vault.figures.on = bool(req["on"])
                        s.vault.version += 1
                        self.persist(req.get("session", ""), s)
                f = s.vault.figures
                return {"ok": True, "on": bool(f and f.on), "used": f is not None, "figures": len(f.issued) if f else 0}
            if op == "mask_prompt":
                self.receive(req.get("session", ""), s, req["text"])
                masked, items = self.mask_text(s, req["text"], "user_text")
                if items:
                    s.stats["prompts_blocked"] += 1
                    s.stats["values_masked"] += len(items)
                    self.persist(req.get("session", ""), s)
                return {"ok": True, "masked": masked, "items": items}
            if op == "preview":
                masked, items = self.mask_text(s, req["text"], "user_text", vault=s.vault.clone())
                return {"ok": True, "masked": masked, "items": items}
            if op == "mask_obj":
                how = self.how(req)
                if req.get("call") in self.real_calls:
                    self.real_calls.discard(req["call"])
                    how["every"] = True
                obj, n = self.mask_obj(s, req["obj"], how=how)
                if n:
                    s.stats["tool_outputs_masked"] += 1
                    s.stats["values_masked"] += n
                    self.persist(req.get("session", ""), s)
                f = s.vault.figures
                return {"ok": True, "obj": obj, "count": n, "business": bool(f and f.on)}
            if op == "unmask_obj":
                unknown = self.unknown_placeholders(s, req["obj"])
                f, tool, disguised = s.vault.figures, req.get("tool"), False
                given = req["obj"]
                if req.get("handoff") and isinstance(given, dict):  # the parts that another session's Claude reads
                    texts = self.hand_off(s, {k: v for k, v in given.items() if k in req["handoff"]})
                    rest = s.vault.unmask_obj({k: v for k, v in given.items() if k not in texts})
                    obj = {k: texts[k] if k in texts else rest[k] for k in given}
                    return {"ok": True, "obj": obj, "changed": obj != given, "unknown": unknown, "disguised": False}
                if f is not None:
                    raw = json.dumps(given, ensure_ascii=False)
                    if tool != "Bash":
                        given = walk_strings(given, lambda t: f.restore(t, bare=True))  # a file or a page gets real amounts
                    elif fig.MARK in raw:
                        self.real_calls = set(list(self.real_calls)[-500:]) | {str(req.get("call"))}
                    if tool == "Bash" and isinstance(given, dict):
                        command = str(given.get("command") or "")
                        disguised = bool(fig.WRITES.search(re.sub(r"\d?>&\d|[&\d]?>\s*/dev/null", "", command)) and f.has_bare(command))
                obj = s.vault.unmask_obj(given)
                changed = obj != req["obj"]
                if changed:
                    s.stats["tool_inputs_restored"] += 1
                return {"ok": True, "obj": obj, "changed": changed, "unknown": unknown, "disguised": disguised}
            if op == "reveal":
                key = (req.get("session", ""), req.get("message", ""))
                text, notes = req["text"], self.fences.pop(key, None)
                fence, table = notes if notes else (None, None)
                if s.vault.figures is not None:
                    text, table = reveal_figures(s.vault.figures, text, table, bool(fence), bool(req.get("final")))
                text, fence = reveal(s.vault, text, fence, req.get("style", "bold"))
                if (fence or table) and not req.get("final"):
                    self.fences[key] = (fence, table)
                if len(self.fences) > 1000:
                    self.fences.clear()
                return {"ok": True, "text": text, "changed": text != req["text"]}
            if op == "unmask_text":
                t = s.vault.unmask(req["text"])
                return {"ok": True, "text": t, "changed": t != req["text"]}
            if op == "vault":
                return {"ok": True, "items": [{"placeholder": p, "value": v} for p, v in s.vault.items()]}
            return {"ok": False, "error": f"unknown op {op!r}"}


def walk_strings(o, fn):
    if isinstance(o, str):
        return fn(o)
    if isinstance(o, list):
        return [walk_strings(x, fn) for x in o]
    if isinstance(o, dict):
        return {k: walk_strings(v, fn) for k, v in o.items()}
    return o


CELL_NUM_RE = re.compile(rf"(?<![\w.,{fig.MARK}])(?:{fig.SYM}[ ]?)?[-−(]?{fig.NUM}(?![\w]*[A-Za-z]{{3}}|[.,]?\d){fig.NOT_PCT}")
MARK_ALONE = re.compile(rf"{fig.MARK}(?!{fig._SP}?{fig.SYM}?{fig._SP}?[-−(]?\d)")
UNSURE = ("\n\n⚠️ maskguard: this reply may contain amounts that were not turned back into real ones. "
          "Check its figures against your file before you use them.\n")


def reveal_figures(f: fig.Figures, text: str, state: dict | None, in_code: bool, final: bool) -> tuple[str, dict]:
    """Amounts marked ¤ become placeholders for reveal().  Where Claude marked only a table's heading, the column's
    amounts are converted too; a mark that belongs to no amount gets a warning under the reply."""
    st = state or {"cols": None, "unsure": False}
    out = []
    for line in text.splitlines(keepends=True):
        bar = line.lstrip().startswith("|")
        if not bar:
            st["cols"] = None
        elif st["cols"] is None:
            cells = line.split("|")
            st["cols"] = [i for i, c in enumerate(cells) if MARK_ALONE.search(c)]
            line = "|".join(MARK_ALONE.sub("", c) if i in st["cols"] else c for i, c in enumerate(cells))
        elif st["cols"]:
            cells = line.split("|")
            for i in st["cols"]:
                if i < len(cells) and fig.MARK not in cells[i]:
                    cells[i] = CELL_NUM_RE.sub(lambda m: fig.MARK + m.group(), cells[i])
            line = "|".join(cells)
        line = f.mark_bare(line)
        if MARK_ALONE.search(line):
            st["unsure"] = True
        out.append(f.as_placeholders(line))
    joined = "".join(out)
    if final and st["unsure"] and f.issued:
        joined += UNSURE
    return joined, st


class Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        line = self.rfile.readline(MAX_REQUEST + 1)
        try:
            if len(line) > MAX_REQUEST:
                raise ValueError("request too large")
            resp = self.server.state.handle(json.loads(line))
        except Exception as e:  # report, never crash the server; never echo values
            resp = {"ok": False, "error": type(e).__name__}
        self.wfile.write((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8", "surrogatepass"))


# A code fence, also inside a list or a quote: group 1 is what stands before it.
FENCE_RE = re.compile(r"^((?:[ \t>]|[-*+][ \t]|\d+[.)][ \t])*)(`{3,}(?!.*`)|~{3,})")
INLINE_CODE_RE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)
NO_MARK_BEFORE = set(":/=(<[@\\")  # bold only: "**" next to these may show as stars
_PH = re.sub(r"\((?!\?)", "(?:", ph.TOLERANT_RE.pattern)  # the placeholder pattern without groups
# [text](address) and bare web addresses: markup inside would break them, so the whole link is underlined
LINK_RE = re.compile(rf"!?\[[^\[\]\n]*\]\((?:{_PH}|[^()\s])*\)|(?:https?://|mailto:|tel:)(?:{_PH}|[^\s<>()\[\]\"'`|])+")
IN_LINK_RE = re.compile(r"\]\(<?[^\s)]*$|(?:https?://|mailto:|tel:)\S*$|<[A-Za-z/][^<>]*$")  # markup here would break the link
MARKDOWN_RE = re.compile(r"[\\`*~\[\]<>&|]|(?<![A-Za-z0-9])_|_(?![A-Za-z0-9])")


def _underline(value: str) -> str:
    """The value underlined and shown literally, whatever characters it contains."""
    out = []
    for line in value.split("\n"):
        core = line.strip()
        i = line.find(core)
        marked = f"<u>{MARKDOWN_RE.sub(lambda m: chr(92) + m.group(0), core)}</u>" if core else ""
        out.append(line[:i] + marked + line[i + len(core):] if core else line)
    return "\n".join(out)


def _reveal_marked(vault: Vault, text: str, style: str) -> str:
    def repl(m: re.Match) -> str:
        v = vault.lookup(ph.canonical(m))
        if v is None:
            return m.group(0)
        if style == "underline":
            return v if IN_LINK_RE.search(ph.TOLERANT_RE.sub("x", text[:m.start()])) else _underline(v)
        before = text[m.start() - 1] if m.start() else " "
        safe = ("\n" not in v and v.strip() == v and not any(c in v for c in "*_`[]")
                and before not in NO_MARK_BEFORE and not before.isalnum())
        return f"**{v}**" if safe else v

    if style != "underline":
        return ph.TOLERANT_RE.sub(repl, text)
    out, last = [], 0
    for link in LINK_RE.finditer(text):
        shown = vault.unmask(link.group())
        if shown == link.group() or link.group().startswith("!"):
            continue
        out += [_reveal_text(text, last, link.start(), repl), f"<u>{shown}</u>"]
        last = link.end()
    return "".join(out) + _reveal_text(text, last, len(text), repl)


def _reveal_text(text: str, start: int, end: int, repl) -> str:
    """text[start:end] with its placeholders replaced; repl still sees what stands before them."""
    out, last = [], start
    for m in ph.TOLERANT_RE.finditer(text, start, end):
        out += [text[last:m.start()], repl(m)]
        last = m.end()
    return "".join(out) + text[last:end]


def _reveal_inline_code(vault: Vault, code: re.Match, style: str) -> str:
    """Markup inside code shows as text, so the code is split and the value's own piece underlined."""
    ticks, body = code.groups()
    if style != "underline":
        return vault.unmask(code.group(0))
    out, last = [], 0
    for m in ph.TOLERANT_RE.finditer(body):
        v = vault.lookup(ph.canonical(m))
        if v is None:
            continue
        if "`" in v or "\n" in v:
            return vault.unmask(code.group(0))
        if body[last:m.start()].strip():
            out.append(f"{ticks}{body[last:m.start()]}{ticks}")
        out.append(f"<u>{ticks}{v}{ticks}</u>")
        last = m.end()
    if not out:
        return code.group(0)
    if body[last:].strip():
        out.append(f"{ticks}{body[last:]}{ticks}")
    return "".join(out)


def _values_in(vault: Vault, line: str) -> list[str]:
    return [v for m in ph.TOLERANT_RE.finditer(line) if (v := vault.lookup(ph.canonical(m))) is not None]


def _code_block_note(values: list[str], before: str) -> str:
    """Nothing can be underlined inside a code block, so the hidden values are listed under it."""
    shown = []
    for v in dict.fromkeys(values):
        first = v.strip().split("\n")[0]
        shown.append(_underline(first[:60]) + ("…" if first[:60] != v.strip() else ""))
    lead = re.sub(r"[^ \t>]", " ", before)
    return f"{lead.rstrip()}\n{lead}🔒 Hidden from Claude in this code: {', '.join(shown)}\n{lead.rstrip()}\n"


def reveal(vault: Vault, text: str, state: tuple | None, style: str) -> tuple[str, tuple | None]:
    """Turn placeholders back into values for display, underlined (or bold) so the user can
    tell which ones Claude never saw.  `state` is the code block still open after the
    previous batch of lines: (fence, what stands before it, values seen in it)."""
    out = []
    for line in text.splitlines(keepends=True):
        m = FENCE_RE.match(line)
        if state:
            fence, before, values = state
            out.append(vault.unmask(line))
            values += _values_in(vault, line)
            if m and m.group(2)[0] == fence[0] and len(m.group(2)) >= len(fence) and not line.strip(" \t\r\n`~>"):
                if values and style == "underline":
                    out.append(("" if line.endswith("\n") else "\n") + _code_block_note(values, before))
                state = None
            continue
        if m:
            state = (m.group(2), m.group(1), _values_in(vault, line))
            out.append(vault.unmask(line))
            continue
        if style not in ("bold", "underline"):
            out.append(vault.unmask(line))
            continue
        last = 0
        for c in INLINE_CODE_RE.finditer(line):
            out.append(_reveal_marked(vault, line[last:c.start()], style))
            out.append(_reveal_inline_code(vault, c, style))
            last = c.end()
        out.append(_reveal_marked(vault, line[last:], style))
    return "".join(out), state


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def _code_mtimes() -> dict[str, int]:
    out = {}
    for f in Path(__file__).parent.rglob("*.py"):
        try:
            out[str(f)] = f.stat().st_mtime_ns
        except OSError:  # being replaced right now
            out[str(f)] = 0
    return out


def serve(home: Path | None = None) -> int:
    home = home or config_mod.home()
    home.mkdir(parents=True, exist_ok=True)
    os.chmod(home, 0o700)
    path = socket_path(home)
    # Another instance already serving?  Then exit quietly.
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
            c.settimeout(1)
            c.connect(str(path))
            return 0
    except OSError:
        pass
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    old = os.umask(0o177)
    try:
        srv = Server(str(path), Handler)
    finally:
        os.umask(old)
    os.chmod(path, 0o600)
    srv.state = State()

    code = _code_mtimes()

    def idle_watch():
        srv.state.purge_old()
        last_purge = time.time()
        while True:
            time.sleep(10)
            if time.time() - last_purge > 86400:
                srv.state.purge_old()
                last_purge = time.time()
            quiet = time.time() - srv.state.last_request
            if quiet > IDLE_EXIT_SECONDS or (quiet > 5 and _code_mtimes() != code and srv.state.all_saved()):
                srv.shutdown()  # after an update, the next request starts the new version
                return

    threading.Thread(target=idle_watch, daemon=True).start()
    try:
        srv.serve_forever()
    finally:
        try:
            path.unlink()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(serve())
