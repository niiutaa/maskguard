"""maskguard command line (stdlib only on the client side).

  maskguard setup [--ner]                    install pinned dependencies into ~/.maskguard/venv
  maskguard start | stop | serve | status
  maskguard review [--id N] [--once]        interactive terminal review
  maskguard mask TEXT | SEG:START-END [--type T]
  maskguard unmask N
  maskguard send | reject
  maskguard add-term TERM [--type T] | allow TERM
  maskguard preview TEXT
  maskguard vault [--reveal]
  maskguard open                             print/open the web review page

--plain   no ANSI colours (used by the Claude Code hook)
--safe    never print real values (used when output may reach the model)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request

from . import config as config_mod

STYLE = {"on": "\x1b[30;43m", "off": "\x1b[9;2m", "tag": "\x1b[2m", "dim": "\x1b[2m", "b": "\x1b[1m",
         "red": "\x1b[31m", "green": "\x1b[32m", "x": "\x1b[0m"}


class Out:
    def __init__(self, plain: bool, safe: bool):
        self.plain, self.safe = plain, safe

    def s(self, k: str) -> str:
        return "" if self.plain else STYLE[k]


def runtime() -> dict | None:
    p = config_mod.home() / "runtime.json"
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return None


def proxy_alive(rt: dict | None, timeout: float = 1.5) -> bool:
    if not rt:
        return False
    try:
        with urllib.request.urlopen(rt["proxy_url"] + "/_maskguard/health", timeout=timeout) as r:
            return json.load(r).get("service") == "maskguard"
    except (OSError, ValueError):
        return False


class Api:
    def __init__(self, rt: dict):
        self.base = f"http://127.0.0.1:{rt['control_port']}"
        self.token = rt["token"]

    def call(self, path: str, body: dict | None = None, raw: bool = False):
        req = urllib.request.Request(self.base + path, method="GET" if body is None else "POST",
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"X-Maskguard-Token": self.token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                data = r.read()
        except urllib.error.HTTPError as e:
            data = e.read()
            try:
                raise SystemExit("maskguard: " + json.loads(data).get("error", str(e)))
            except ValueError:
                raise SystemExit(f"maskguard: {e}")
        return data if raw else json.loads(data)


def need_api() -> Api:
    rt = runtime()
    if not proxy_alive(rt):
        raise SystemExit("maskguard proxy is not running. Start it with: maskguard start")
    return Api(rt)


# ---------------------------------------------------------------------------
# rendering

def render_view(v: dict, o: Out, context_lines: int | None = None) -> str:
    lines = [f"{o.s('b')}Held request #{v['id']}{o.s('x')}  {v['route']}  auto-reject in {int(v['expires_in'])}s"]
    for seg in v["segments"]:
        spans = [s for s in v["spans"] if s["segment"] == seg["id"]]
        lines.append(f"\n{o.s('dim')}── segment {seg['id']} ({seg['kind']}) — original{o.s('x')}")
        if o.safe:
            lines.append("(hidden: --safe)")
        else:
            active = [s for s in spans if s["active"]]
            drawn = sorted(active + [s for s in spans if not s["active"] and not any(
                a["start"] < s["end"] and s["start"] < a["end"] for a in active)], key=lambda s: s["start"])
            text, pos, buf = seg["text"], 0, []
            for s in drawn:
                if s["start"] < pos:
                    continue
                buf.append(text[pos:s["start"]])
                val = text[s["start"]:s["end"]]
                if o.plain:
                    buf.append(f"⟦{s['n']}:{s['type']} {val}⟧" if s["active"] else f"⟦{s['n']}:unmasked {val}⟧")
                else:
                    buf.append(f"{o.s('on' if s['active'] else 'off')}{val}{o.s('x')}{o.s('tag')}[{s['n']}:{s['type']}]{o.s('x')}")
                pos = s["end"]
            buf.append(text[pos:])
            body = "".join(buf)
            if context_lines is not None and len(text) > 3000:
                body = _compact(body, context_lines)
            lines.append(body)
        lines.append(f"{o.s('dim')}── segment {seg['id']} — sent as{o.s('x')}")
        masked = seg["masked"]
        lines.append(_compact(masked, context_lines) if context_lines is not None and len(masked) > 3000 else masked)
    lines.append(f"\n{o.s('b')}Spans{o.s('x')}")
    if not v["spans"]:
        lines.append("  (none detected)")
    for s in v["spans"]:
        state = "masked  " if s["active"] else "UNMASKED"
        val = "" if o.safe else f"  {s['text']!r}"
        lines.append(f"  {s['n']:>3}  {state}  {s['type']:<16} seg {s['segment']}:{s['start']}-{s['end']}  ({s['source']}){val}")
    lines.append(f"\npayload sha256 {v['payload_sha256'][:16]}…  {v['payload_bytes']} bytes")
    return "\n".join(lines)


def _compact(text: str, ctx: int) -> str:
    ls = text.split("\n")
    keep = set()
    for i, ln in enumerate(ls):
        if "⟦" in ln or "\x1b[30;43m" in ln or "\x1b[9;2m" in ln or "<<" in ln:
            keep.update(range(max(0, i - ctx), min(len(ls), i + ctx + 1)))
    out, last = [], -1
    for i in sorted(keep):
        if i != last + 1:
            out.append("   …")
        out.append(ls[i])
        last = i
    if last != len(ls) - 1:
        out.append("   …")
    return "\n".join(out) if keep else f"   … ({len(ls)} lines, nothing detected)"


def _remember_sha(v: dict) -> None:
    p = config_mod.home() / "last_review.json"
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"id": v["id"], "sha256": v["payload_sha256"]}, f)


def _last_sha() -> dict | None:
    try:
        return json.loads((config_mod.home() / "last_review.json").read_text())
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------------------
# commands

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NER_MODEL_URL = ("https://github.com/explosion/spacy-models/releases/download/"
                 "en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl")


def deps_ok() -> bool:
    try:
        import httpx, starlette, uvicorn  # noqa: F401
        return True
    except ImportError:
        return False


def cmd_setup(a, o) -> int:
    """Create ~/.maskguard/venv and install the pinned dependencies (explicit, user-run)."""
    if sys.version_info < (3, 11):
        print("maskguard needs Python 3.11 or newer.")
        return 1
    home = config_mod.home()
    venv = home / "venv"
    py = venv / "bin" / "python"
    home.mkdir(parents=True, exist_ok=True)
    os.chmod(home, 0o700)
    steps = []
    if not py.exists():
        steps.append(("create Python environment", [sys.executable, "-m", "venv", str(venv)]))
    steps.append(("install pinned dependencies (from PyPI)",
                  [str(py), "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r",
                   os.path.join(ROOT, "requirements.lock")]))
    if a.ner:
        steps.append(("install NER dependencies (from PyPI)",
                      [str(py), "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r",
                       os.path.join(ROOT, "requirements-ner.lock")]))
        steps.append(("install spaCy model en_core_web_sm 3.8.0 (from GitHub)",
                      [str(py), "-m", "pip", "install", "--disable-pip-version-check", "-q", "--no-deps",
                       NER_MODEL_URL]))
    for label, argv in steps:
        print(f"- {label}…", flush=True)
        r = subprocess.run(argv, capture_output=True, text=True)
        if r.returncode != 0:
            print((r.stdout + r.stderr).strip()[-2000:])
            print(f"setup failed at: {label}")
            return 1
    print(f"maskguard dependencies installed in {venv}")
    if a.ner:
        print("NER installed. Turn it on with `ner = true` under [detectors] in ~/.maskguard/config.toml.")
    print("Next: maskguard start")
    return 0


def ensure_config() -> bool:
    """Create ~/.maskguard/config.toml from the template. Its existence arms the hooks."""
    home = config_mod.home()
    cfg = home / "config.toml"
    if cfg.exists():
        return False
    home.mkdir(parents=True, exist_ok=True)
    os.chmod(home, 0o700)
    with open(os.path.join(ROOT, "config.template.toml")) as src:
        data = src.read()
    fd = os.open(cfg, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(data)
    return True


def cmd_start(a, o: Out) -> int:
    if not deps_ok():
        print("maskguard's dependencies are not installed yet. Run: maskguard setup   (or /maskguard:setup)")
        return 1
    if ensure_config():
        print(f"created {config_mod.home() / 'config.toml'} (default settings; the safety hooks are now active)")
    rt = runtime()
    if not proxy_alive(rt):
        home = config_mod.home()
        home.mkdir(parents=True, exist_ok=True)
        log = open(home / "proxy.log", "ab")
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join([os.path.dirname(os.path.dirname(__file__)), env.get("PYTHONPATH", "")])
        subprocess.Popen([sys.executable, "-m", "maskguard", "serve"], stdout=log, stderr=log,
                         stdin=subprocess.DEVNULL, start_new_session=True, env=env)
        for _ in range(100):
            time.sleep(0.1)
            rt = runtime()
            if proxy_alive(rt, 0.5):
                break
        else:
            print(f"maskguard failed to start; see {home / 'proxy.log'}")
            return 1
    cfg = config_mod.load()
    print(f"maskguard proxy running on {rt['proxy_url']} (review mode: {cfg.review_mode})")
    print("\nPoint Claude Code at it (must be set before claude starts):")
    print(f"  export ANTHROPIC_BASE_URL={rt['proxy_url']}")
    print("  # or add to .claude/settings.local.json:  {\"env\": {\"ANTHROPIC_BASE_URL\": \"" + rt["proxy_url"] + "\"}}")
    print("\nReview held requests in another terminal:  maskguard review")
    if not o.safe:
        print(f"or in the browser:  http://127.0.0.1:{rt['control_port']}/?token={rt['token']}")
    return 0


def cmd_stop(a, o) -> int:
    rt = runtime()
    if not rt or not proxy_alive(rt):
        print("maskguard is not running")
        return 0
    os.kill(rt["pid"], signal.SIGTERM)
    print("maskguard stopped (held requests were rejected)")
    return 0


def cmd_status(a, o) -> int:
    rt = runtime()
    env = os.environ.get("ANTHROPIC_BASE_URL", "")
    if not proxy_alive(rt):
        print("maskguard: NOT running")
        print(f"ANTHROPIC_BASE_URL={env or '(unset)'}")
        return 1
    s = Api(rt).call("/api/status")["data"]
    print(f"maskguard: running at {rt['proxy_url']}  (review mode: {s['review_mode']})")
    routed = env.rstrip("/") == rt["proxy_url"]
    print(f"ANTHROPIC_BASE_URL={env or '(unset)'}  {'✓ routed through maskguard' if routed else '✗ NOT routed through maskguard'}")
    print(f"held now: {len(s['pending'])}   stats: {json.dumps(s['stats'])}")
    print(f"vault (types → count): {json.dumps(s['vault'])}")
    print(f"placeholder fixes (model altered case/spacing): {s['tolerant_placeholder_fixes']}   "
          f"unknown placeholders from model: {s['unknown_placeholders']}")
    return 0


def _view(api: Api, pid) -> dict:
    return api.call(f"/api/pending/{pid or 'next'}")["data"]


def cmd_review(a, o: Out) -> int:
    api = need_api()
    if a.once or not sys.stdin.isatty():
        try:
            v = _view(api, a.id)
        except SystemExit as e:
            print(str(e).replace("maskguard: ", ""))
            return 0
        print(render_view(v, o, context_lines=a.context))
        _remember_sha(v)
        print("\nNext: /maskguard:unmask N · /maskguard:mask TEXT · /maskguard:send · /maskguard:reject")
        return 0
    print("maskguard review — waiting for held requests (Ctrl-C to quit)")
    help_ = ("commands: u N (toggle span N) · m TEXT [--type T] · m SEG:A-B [T] · s (send) · r (reject) · "
             "f (full payload) · a TERM [T] (always mask) · n TERM (never mask) · enter (refresh) · q")
    shown = None
    down = False
    while True:
        try:
            rt = runtime()  # follow proxy restarts (new control port/token)
            if rt:
                api = Api(rt)
            st = api.call("/api/status")["data"]
            if down:
                print("(proxy is back)")
                down = False
            if not st["pending"]:
                if shown is not None:
                    print("\n(queue empty — waiting)")
                    shown = None
                time.sleep(0.5)
                continue
            pid = a.id or st["pending"][0]["id"]
            v = _view(api, pid)
            if shown != (v["id"], v["payload_sha256"]):
                print("\n" + "═" * 72)
                print(render_view(v, o, context_lines=a.context))
                print(help_)
                shown = (v["id"], v["payload_sha256"])
            line = input(f"review #{v['id']}> ").strip()
        except (KeyboardInterrupt, EOFError):
            print()
            return 0
        except SystemExit as e:
            print(e)
            continue
        except OSError:  # proxy stopped or restarting: wait for it instead of crashing
            if not down:
                print("\n(proxy unreachable; waiting for it to come back)")
                down = True
                shown = None
            time.sleep(1)
            continue
        if not line:
            shown = None
            continue
        cmd, _, rest = line.partition(" ")
        try:
            if cmd in ("q", "quit"):
                return 0
            elif cmd in ("u", "unmask"):
                api.call(f"/api/pending/{v['id']}/toggle", {"n": int(rest)})
            elif cmd in ("m", "mask"):
                api.call(f"/api/pending/{v['id']}/mask", _mask_body(rest))
            elif cmd in ("s", "send"):
                # approve exactly the payload that was just displayed
                api.call(f"/api/pending/{v['id']}/approve", {"sha256": shown[1]})
                print(f"{o.s('green')}sent #{v['id']}{o.s('x')}")
            elif cmd in ("r", "reject"):
                api.call(f"/api/pending/{v['id']}/reject", {})
                print(f"{o.s('red')}rejected #{v['id']} — nothing was sent{o.s('x')}")
            elif cmd == "f":
                print(api.call(f"/api/pending/{v['id']}/payload", raw=True).decode())
            elif cmd in ("a", "n"):
                term, ty = _term_type(rest)
                api.call("/api/dictionary", {"action": "add_term" if cmd == "a" else "allow", "term": term, "type": ty})
            else:
                print(help_)
        except SystemExit as e:
            print(e)
        except ValueError:
            print(help_)
        except OSError:
            print("proxy unreachable; the command was not applied")
        shown = None if cmd not in ("s", "r", "f") else shown


def _term_type(rest: str) -> tuple[str, str]:
    m = re.match(r"(.*?)\s+--type\s+(\S+)\s*$", rest)
    return (m.group(1), m.group(2)) if m else (rest, "CUSTOM")


def _mask_body(rest: str) -> dict:
    text, ty = _term_type(rest.strip())
    m = re.fullmatch(r"(\d+):(\d+)-(\d+)(?:\s+(\S+))?", text)
    if m:
        return {"segment": int(m.group(1)), "start": int(m.group(2)), "end": int(m.group(3)),
                "type": m.group(4) or ty}
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1]
    return {"text": text, "type": ty}


def cmd_mask(a, o) -> int:
    api = need_api()
    v = _view(api, a.id)
    body = _mask_body(" ".join(a.target) + (f" --type {a.type}" if a.type else ""))
    v = api.call(f"/api/pending/{v['id']}/mask", body)["data"]
    print(render_view(v, o, context_lines=a.context))
    _remember_sha(v)
    return 0


def cmd_unmask(a, o) -> int:
    api = need_api()
    v = _view(api, a.id)
    v = api.call(f"/api/pending/{v['id']}/toggle", {"n": a.n})["data"]
    print(render_view(v, o, context_lines=a.context))
    _remember_sha(v)
    return 0


def cmd_send(a, o) -> int:
    api = need_api()
    v = _view(api, a.id)
    last = _last_sha()
    if not last or last["id"] != v["id"] or last["sha256"] != v["payload_sha256"]:
        print(render_view(v, o, context_lines=a.context))
        _remember_sha(v)
        print("\nThe payload changed since you last reviewed it (or you haven't reviewed it). "
              "Check the preview above and run send again.")
        return 1
    api.call(f"/api/pending/{v['id']}/approve", {"sha256": last["sha256"]})
    print(f"sent request #{v['id']} (sha256 {last['sha256'][:16]}…)")
    return 0


def cmd_reject(a, o) -> int:
    api = need_api()
    v = _view(api, a.id)
    api.call(f"/api/pending/{v['id']}/reject", {})
    print(f"rejected request #{v['id']} — nothing was sent")
    return 0


def _dict_cmd(action: str, term: str, ty: str) -> None:
    rt = runtime()
    if proxy_alive(rt):
        Api(rt).call("/api/dictionary", {"action": action, "term": term, "type": ty})
    elif action == "add_term":
        config_mod.persist_dictionary(add_term=(term, ty))
    else:
        config_mod.persist_dictionary(allow=term)


def cmd_add_term(a, o) -> int:
    term = " ".join(a.term)
    _dict_cmd("add_term", term, a.type or "CUSTOM")
    print("added to always-mask dictionary" + ("" if o.safe else f": {term!r}"))
    return 0


def cmd_allow(a, o) -> int:
    term = " ".join(a.term)
    _dict_cmd("allow", term, "CUSTOM")
    print("added to never-mask allowlist" + ("" if o.safe else f": {term!r}"))
    return 0


def cmd_preview(a, o: Out) -> int:
    text = " ".join(a.text) if a.text else sys.stdin.read()
    rt = runtime()
    if proxy_alive(rt):
        d = Api(rt).call("/api/preview", {"text": text})["data"]
        masked, spans = d["masked"], d["spans"]
    else:
        from .masker import Masker
        from .vault import Vault

        m = Masker(config_mod.load(), Vault())
        masked, sp = m.mask_text(text)
        spans = [{"type": s.type, "source": s.source, "text": text[s.start:s.end]} for s in sp]
    print(masked)
    if spans and not o.safe:
        print("\n" + "\n".join(f"  {s['type']:<16} ({s['source']}) {s['text']!r}" for s in spans))
    print("\n(nothing was sent)")
    return 0


def cmd_vault(a, o) -> int:
    api = need_api()
    reveal = a.reveal and not o.safe
    d = api.call("/api/vault" + ("?reveal=1" if reveal else ""))["data"]
    print("placeholder types → count")
    for t, n in d["summary"].items():
        print(f"  {t:<16} {n}")
    if reveal:
        print("\nplaceholder → value  (shown only to you)")
        for p, v in d["entries"]:
            print(f"  {p:<20} {v!r}")
    elif a.reveal:
        print("(--reveal refused in --safe mode)")
    return 0


def cmd_open(a, o) -> int:
    rt = runtime()
    if not proxy_alive(rt):
        raise SystemExit("maskguard proxy is not running")
    url = f"http://127.0.0.1:{rt['control_port']}/?token={rt['token']}"
    if o.safe:
        print("Run `maskguard open` in your own terminal to get the review page link.")
        return 0
    print(url)
    if a.browser and sys.platform == "darwin":
        subprocess.run(["open", url], check=False)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="maskguard")
    ap.add_argument("--plain", action="store_true")
    ap.add_argument("--safe", action="store_true")
    common = argparse.ArgumentParser(add_help=False)  # also accept the flags after the subcommand
    common.add_argument("--plain", action="store_true", default=argparse.SUPPRESS)
    common.add_argument("--safe", action="store_true", default=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="cmd", required=True)
    _add = sub.add_parser
    sub.add_parser = lambda name, **kw: _add(name, parents=[common], **kw)  # type: ignore[method-assign]
    sub.add_parser("serve")
    p = sub.add_parser("setup")
    p.add_argument("--ner", action="store_true", help="also install spaCy and the en_core_web_sm model")
    sub.add_parser("start")
    sub.add_parser("stop")
    sub.add_parser("status")
    for name in ("review", "mask", "unmask", "send", "reject"):
        p = sub.add_parser(name)
        p.add_argument("--id", type=int)
        p.add_argument("--context", type=int, default=2, help="lines of context around spans in long segments")
        if name == "review":
            p.add_argument("--once", action="store_true")
        if name == "mask":
            p.add_argument("target", nargs="+")
            p.add_argument("--type")
        if name == "unmask":
            p.add_argument("n", type=int)
    p = sub.add_parser("add-term")
    p.add_argument("term", nargs="+")
    p.add_argument("--type")
    p = sub.add_parser("allow")
    p.add_argument("term", nargs="+")
    p = sub.add_parser("preview")
    p.add_argument("text", nargs="*")
    p = sub.add_parser("vault")
    p.add_argument("--reveal", action="store_true")
    p = sub.add_parser("open")
    p.add_argument("--browser", action="store_true")
    a = ap.parse_args(argv)
    o = Out(plain=a.plain or not sys.stdout.isatty(), safe=a.safe)
    if a.cmd == "serve":
        from .server import serve

        serve()
        return 0
    fn = {"setup": cmd_setup, "start": cmd_start, "stop": cmd_stop, "status": cmd_status, "review": cmd_review, "mask": cmd_mask,
          "unmask": cmd_unmask, "send": cmd_send, "reject": cmd_reject, "add-term": cmd_add_term,
          "allow": cmd_allow, "preview": cmd_preview, "vault": cmd_vault, "open": cmd_open}[a.cmd]
    return fn(a, o) or 0


if __name__ == "__main__":
    sys.exit(main())
