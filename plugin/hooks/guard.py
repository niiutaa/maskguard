#!/usr/bin/env python3
"""maskguard Claude Code hooks (standard library only; Python 3.9+).

Two ways maskguard can protect a session:

* In-app mode (hook_mode = "mask", the default).  Works inside the Claude
  desktop app's Code tab and in a terminal, with the user's own Claude login.
  - UserPromptSubmit: a prompt that contains personal data is stopped before it
    is sent.  The user sees every substitution highlighted, and the masked
    prompt is copied to the clipboard to paste and send.
  - PostToolUse: tool output (files read, command output…) is masked before
    Claude sees it.
  - PreToolUse: placeholders in tool input are replaced with the real values
    before the tool runs, so edits and commands use real data locally.
  - MessageDisplay: placeholders in Claude's replies are shown as the real
    values, on screen only.
  The values live in memory in a small local process (maskguard.inapp) that
  these hooks start on demand; it listens on a private Unix socket.

* Proxy mode: Claude Code runs with ANTHROPIC_BASE_URL pointing at a running
  maskguard proxy, which masks everything.  When that is detected, the hooks
  step aside.  hook_mode = "block" / "warn" require the proxy instead.

"/maskguard:<cmd>" prompts are always run locally and blocked, so neither the
command nor its output reaches the model.  Any unexpected error blocks the
prompt (fail closed).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("MASKGUARD_HOME", "~/.maskguard")).expanduser()
PROXY_COMMANDS = {"setup", "start", "stop", "review", "mask", "unmask", "send", "reject", "open"}
INAPP_COMMANDS = {"status", "preview", "vault", "add-term", "allow", "pad", "help", "forget", "mask-file",
                   "restore-file", "business", "window"}
COMMANDS = PROXY_COMMANDS | INAPP_COMMANDS
MAX_REASON = 20000
CWD = None  # the session's folder, from the hook event
TAG = "maskguard · only you can see this; nothing was sent to Claude"
PAD_URL = os.environ.get("MASKGUARD_PAD_URL", "https://claude.ai/artifact/WarvbpAGzBpAL8pkQsYd5G")
SESSION_CONTEXT = (
    "maskguard is protecting this session. Personal and secret values (emails, phone numbers, card numbers, "
    "keys, passwords, names the user listed…) are replaced with placeholders such as <<EMAIL_1>> before you see "
    "them, in the user's messages and in tool output. Treat each placeholder as the real value: use it verbatim "
    "in code, file edits and commands. maskguard puts the real value back locally before a tool runs and when "
    "the user reads your reply. Never guess or reconstruct the hidden values, and don't remark on the "
    "placeholders unless the user asks."
)


# Tools whose input is read by Claude itself (a helper agent shares this session's values, so it can use the placeholders).
TO_CLAUDE = {"Agent", "Task", "Workflow", "SubagentHandback", "Skill", "ScheduleWakeup", "CronCreate"}


# Another session has its own values, so this one's placeholders mean nothing there.  In the parts that its Claude reads,
# each becomes one that maskguard resolves in that session (inapp.State.hand_off): no real value is sent.
TO_SESSION = re.compile(r"(?:mcp__ccd_session(?:_mgmt)?__)?(?:start_session|hand_off_to_session|send_message|SendMessage)")
SESSION_TEXT = ["prompt", "background", "title", "name", "message", "summary", "remaining_plan", "text", "content"]


def business_mark(sid: str) -> Path:
    """Exists once business mode has been used in a session.  The hooks tell the local process, which then refuses to pass
    anything on if it has lost that session's secret number: the amounts would go out as they are."""
    return HOME / "business" / hashlib.sha256(sid.encode()).hexdigest()[:16]


def business_note() -> str:
    if str(ROOT / "src") not in sys.path:
        sys.path.insert(0, str(ROOT / "src"))
    from maskguard.figures import NOTE
    return NOTE


def emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False))
    sys.exit(0)


def setting(name: str, default: str) -> str:
    try:
        m = re.search(r'^\s*' + name + r'\s*=\s*"?(\w+)"?', (HOME / "config.toml").read_text(), re.M)
        return m.group(1) if m else default
    except OSError:
        return default


def hook_mode() -> str:
    return setting("hook_mode", "mask")


# ---------------------------------------------------------------------------
# proxy mode
# ---------------------------------------------------------------------------
def _norm(url: str) -> str:
    return url.strip().rstrip("/").replace("://localhost:", "://127.0.0.1:")


def _runtime():
    try:
        return json.loads((HOME / "runtime.json").read_text())
    except (OSError, ValueError):
        return None


def _proxy_healthy(rt) -> bool:
    try:
        with urllib.request.urlopen(rt["proxy_url"] + "/_maskguard/health", timeout=2) as r:
            return json.load(r).get("service") == "maskguard"
    except (OSError, ValueError, KeyError, TypeError):
        return False


def proxy_routed() -> bool:
    """True when this session's API traffic goes through a live maskguard proxy."""
    base = os.environ.get("ANTHROPIC_BASE_URL", "")
    rt = _runtime()
    return bool(base and rt and _norm(base) == _norm(rt.get("proxy_url", "")) and _proxy_healthy(rt))


def desktop_note() -> str:
    if os.environ.get("CLAUDE_CODE_ENTRYPOINT") == "claude-desktop":
        return (" The Claude desktop app sets its own API address for local sessions, so it can't be routed "
                "through the maskguard proxy. Set hook_mode = \"mask\" in ~/.maskguard/config.toml to use "
                "in-app masking instead.")
    return ""


def routing_problem() -> str | None:
    rt = _runtime()
    if rt is None:
        return "the maskguard proxy is not running (run /maskguard:start)"
    if not _proxy_healthy(rt):
        return "the maskguard proxy is not responding (run /maskguard:start)"
    base = os.environ.get("ANTHROPIC_BASE_URL", "")
    if _norm(base) != _norm(rt["proxy_url"]):
        return (f"Claude Code is not routed through maskguard (ANTHROPIC_BASE_URL={base or 'unset'}; "
                f"expected {rt['proxy_url']}). Restart claude with that variable set.")
    return None


# ---------------------------------------------------------------------------
# in-app mode: client for the local maskguard.inapp process
# ---------------------------------------------------------------------------
def socket_path() -> Path:
    """Must match maskguard.inapp.socket_path."""
    p = HOME / "inapp.sock"
    if len(str(p).encode()) < 100:
        return p
    d = Path(tempfile.gettempdir()) / f"maskguard-{os.getuid()}"
    d.mkdir(mode=0o700, exist_ok=True)
    st = d.stat()
    if st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise PermissionError(f"{d} is not private")
    return d / (hashlib.sha256(str(HOME).encode()).hexdigest()[:16] + ".sock")


class Unavailable(Exception):
    pass


def _call(req: dict, timeout: float) -> dict:
    if req.get("session") and business_mark(req["session"]).exists():
        req = {**req, "business": True}
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
        c.settimeout(timeout)
        c.connect(str(socket_path()))
        c.sendall((json.dumps(req, ensure_ascii=False) + "\n").encode("utf-8", "surrogatepass"))
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = c.recv(1 << 20)
            if not chunk:
                break
            buf += chunk
    resp = json.loads(buf)
    if not resp.get("ok"):
        raise Unavailable("the secret number of business mode is lost, so amounts can't be disguised or turned back here; "
                          "start a new session" if resp.get("error") == "BusinessLost" else resp.get("error", "error"))
    return resp


def start_daemon() -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    os.chmod(HOME, 0o700)
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src") + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    log = os.fdopen(os.open(HOME / "inapp.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a")
    subprocess.Popen([sys.executable, "-m", "maskguard.inapp"], env=env, stdin=subprocess.DEVNULL,
                     stdout=log, stderr=log, start_new_session=True, cwd=str(HOME))


def call(req: dict, timeout: float = 20.0) -> dict:
    try:
        return _call(req, timeout)
    except (FileNotFoundError, ConnectionRefusedError):
        pass
    start_daemon()
    deadline = time.time() + 8
    while time.time() < deadline:
        time.sleep(0.1)
        try:
            return _call(req, timeout)
        except (FileNotFoundError, ConnectionRefusedError):
            continue
    raise Unavailable("the local maskguard process did not start (see ~/.maskguard/inapp.log)")


def copy_to_clipboard(text: str) -> bool:
    if setting("copy_masked_prompt", "true").lower() != "true":
        return False
    for argv in (["pbcopy"], ["wl-copy"], ["xclip", "-selection", "clipboard"]):
        if shutil.which(argv[0]):
            try:
                # without a UTF-8 locale (login items, Services) pbcopy garbles non-English text
                subprocess.run(argv, input=text.encode("utf-8"), timeout=3, check=True,
                               env={**os.environ, "LC_ALL": "en_US.UTF-8"})
                return True
            except (OSError, subprocess.SubprocessError):
                return False
    return False


def open_page(url: str) -> bool:
    """Open a web page in the user's browser. Only ever called for the mask pad, with nothing added to its address."""
    if os.environ.get("MASKGUARD_NO_UI"):
        return False
    tool = "open" if sys.platform == "darwin" else "xdg-open"
    if not url.startswith("https://") or not shutil.which(tool):
        return False
    try:
        return subprocess.run([tool, url], stdin=subprocess.DEVNULL, capture_output=True, timeout=5).returncode == 0
    except subprocess.TimeoutExpired:  # some systems wait until the browser closes
        return True
    except OSError:
        return False


def show(value: str, limit: int = 60) -> str:
    v = value.replace("\n", "⏎")
    return v if len(v) <= limit else v[:limit - 1] + "…"


def _rows(items: list[dict], masked: str | None = None) -> list[str]:
    """What was hidden.  With the masked prompt: a value found only in the app's own note is named by its type, because the
    app quotes this message in its next note to another session."""
    seen, rows = set(), []
    for it in items:
        if it["placeholder"] not in seen:
            seen.add(it["placeholder"])
            noted = masked is not None and it["placeholder"] not in masked
            what = f"(in the app's note: {it['type'].replace('_', ' ').lower()})" if noted else show(it["value"])
            rows.append(f"    •  {what}  →  🔒 {it['placeholder']}")
    return rows


def _count(items: list[dict]) -> int:
    return len({it["placeholder"] for it in items})


PH_ANY = re.compile(r"<<[A-Z]+(?:_[A-Z]+)*_\d{1,9}>>")


def marked(masked: str) -> str:
    """Display copy of the masked prompt with each placeholder marked 🔒 (the clipboard gets the plain text)."""
    return PH_ANY.sub(lambda m: "🔒" + m.group(), masked)


FILES_NOTE = ("Files attached with @ go to Claude without any masking, so maskguard removed the @ from: {}.\n"
              "Claude will open them itself and see the masked text.")


# The Claude app puts pasted text between these lines before the hook gets it. They aren't the user's text.
PASTE_TAG = re.compile(r'\n*^[ \t]*</?pasted_content id="[0-9a-fA-F]{1,16}">[ \t]*$\n?', re.M)


# It also puts notes of its own in front of some prompts: the first one of a session without a folder, or the
# report of another session. The user neither wrote them nor can edit them.
APP_NOTE = re.compile(r"\s*<system-reminder>\n.*?\n</system-reminder>[ \t]*(?:\n\s*|$)", re.S)


def without_app_text(text: str) -> str:
    """The prompt as the user wrote it."""
    if PASTE_TAG.search(text):
        text = PASTE_TAG.sub("\n", text).strip("\n")
    while True:
        m = APP_NOTE.match(text)
        if not m or not text[m.end():].strip():
            return text
        text = text[m.end():]


APP_NOTE_HIDDEN = ("The Claude app adds a note of its own to this message, and {} hidden value{} only there, not in your text.\n"
                   "The note was left out, so what is ready to send is exactly what you wrote. /maskguard:vault --reveal shows the value.")


def blocked_prompt_message(masked: str, items: list[dict], copied: bool, files: list[str] = ()) -> str:
    n = _count(items)
    noted = _count([it for it in items if it["placeholder"] not in masked])
    shown = marked(masked) if copied else masked  # if they must copy it from here, keep it clean
    how = "already on your clipboard: press ⌘V, then Enter" if copied else "copy it, paste it and press Enter"
    return "\n".join([
        (f"🛡️ maskguard hid {n} private value{'s' if n != 1 else ''}. Nothing was sent." if n or not files
         else "🛡️ An attached file may hold private data. Nothing was sent."),
        "",
        f"Ready to send ({how}):",
        "",
        "    " + shown.replace("\n", "\n    "),
        "",
        *([FILES_NOTE.format(", ".join(files)), ""] if files else []),
        *([APP_NOTE_HIDDEN.format(noted, " was" if noted == 1 else "s were"), ""] if noted else []),
        *(["Hidden from Claude:", *_rows(items, masked), ""] if items else []),
        "Claude's reply will show you the real values.",
        "Wrongly hidden?  /maskguard:allow \"text\"   ·   Missed one?  /maskguard:add-term \"text\"",
    ])


def blocked_prompt_notice(items: list[dict], copied: bool) -> str:
    n = _count(items)
    if not n:
        return ("🛡️ maskguard stopped an unmasked file. "
                + ("Safe prompt copied: press ⌘V, then Enter." if copied else "Open the details to copy the safe prompt."))
    tail = "Masked prompt copied: press ⌘V, then Enter." if copied else "Open the details to copy the masked prompt."
    return f"🛡️ maskguard hid {n} private value{'s' if n != 1 else ''}. {tail}"


def preview_message(masked: str, items: list[dict]) -> str:
    n = _count(items)
    return "\n".join([f"🛡️ Preview: maskguard would hide {n} value{'s' if n != 1 else ''}. Nothing was sent.", "",
                      "    " + marked(masked).replace("\n", "\n    "), "", "Hidden from Claude:", *_rows(items)])


# ---------------------------------------------------------------------------
# files
# ---------------------------------------------------------------------------
def filemask():
    if str(ROOT / "src") not in sys.path:
        sys.path.insert(0, str(ROOT / "src"))
    from maskguard import filemask as fm
    return fm


MENTION_RE = re.compile(r'(?<!\S)@(?:"([^"\n]+)"|(\S+))')
MAX_MENTION = 5 << 20


def resolve(name: str) -> Path:
    p = Path(name).expanduser()
    return p if p.is_absolute() else Path(CWD or os.getcwd()) / p


def detach_files(prompt: str, sid: str) -> tuple[str, list[str]]:
    """Claude Code adds @-mentioned files to the conversation without running the tool hooks, so their
    content would reach Claude unmasked.  Drop the @ for files that hold private data or can't be
    checked: Claude then opens them with Read, where the hooks mask them."""
    fm = None
    files = []

    def private(p: Path) -> bool:
        nonlocal fm
        fm = fm or filemask()
        ext = p.suffix.lower()
        if ext in fm.IMAGES:
            return False  # pictures aren't inspected anywhere; see the README's limitations
        if ext in fm.DOCS or p.stat().st_size > MAX_MENTION:
            return True
        try:
            text = fm.decode_text(p.read_bytes())[0]
        except fm.FileMaskError:
            return True
        return bool(call({"op": "preview", "session": sid, "text": text})["items"])

    def repl(m: re.Match) -> str:
        quoted, bare = m.group(1), m.group(2)
        raw = quoted or bare
        for cand in dict.fromkeys((raw, raw.rstrip(".,;:!?)»\"'"), re.sub(r"#L?\d+(?:-L?\d+)?$", "", raw))):
            try:
                if not cand or not resolve(cand).is_file():
                    continue
                if not private(resolve(cand)):
                    return m.group(0)
            except OSError:
                pass  # can't be read here: don't let it go out unchecked
            files.append(cand)
            return f'"{quoted}"' if quoted else bare
        return m.group(0)

    return MENTION_RE.sub(repl, prompt), files


def masked_copy_dir(sid: str) -> Path:
    return HOME / "masked" / hashlib.sha256(sid.encode()).hexdigest()[:16]


def masked_document(path: str, sid: str) -> str | None:
    """For Read: PDF and Office files reach Claude as binary data the hooks can't mask.  Write their text,
    masked, to a private folder and return that path (None: not such a file)."""
    if Path(path).suffix.lower() not in (".pdf", ".docx", ".docm", ".xlsx", ".xlsm", ".pptx", ".pptm", ".doc",
                                         ".rtf", ".odt"):
        return None
    src = resolve(path)
    if not src.is_file():
        return None  # let Read report it
    fm = filemask()
    text, _, _, notes = fm.read_document(src)
    note = "".join(f" Note: {n}." for n in notes)
    masked, _ = fm.mask_text(f"[maskguard: the text of {src.name}, with private values replaced by "
                             f"placeholders.{note}]\n\n{text}", call, sid)
    d = masked_copy_dir(sid)
    d.mkdir(parents=True, exist_ok=True)
    for x in (d.parent, d):
        os.chmod(x, 0o700)
    out = d / (fm.safe_stem(src.stem, call, sid) + "-" + hashlib.sha256(str(src).encode()).hexdigest()[:8] + ".txt")
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(masked)
    return str(out)


def file_command(cmd: str, args: list[str]) -> str:
    if not args:
        return f"usage: /maskguard:{cmd} <file> [more files]"
    fm = filemask()
    out = []
    for a in args:
        try:
            if cmd == "mask-file":
                r = fm.mask_file(resolve(a), call)
                out.append(f"✓ {r['path']}\n   {r['count']} private value(s) hidden. Look it over, then attach it in chat.")
            else:
                r = fm.restore_file(resolve(a), call)
                left = f" {r['unknown']} placeholder(s) are unknown here and were left as they are." if r["unknown"] else ""
                out.append(f"✓ {r['path']}\n   {r['count']} real value(s) put back.{left}")
            out += [f"   Note: {n}." for n in r["notes"]]
        except (fm.FileMaskError, OSError) as e:
            out.append(f"✗ {a}: {e if isinstance(e, fm.FileMaskError) else e.strerror}. No file was made.")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# /maskguard:<cmd>
# ---------------------------------------------------------------------------
def _type_arg(args: list[str]) -> tuple[list[str], str | None]:
    if "--type" in args:
        i = args.index("--type")
        t = args[i + 1] if i + 1 < len(args) else None
        return args[:i] + args[i + 2:], t
    return args, None


def window_command(args: list[str]) -> str:
    """Install maskguard.app and the right-click actions, or take them away."""
    if args not in ([], ["remove"]):
        return "usage: /maskguard:window   or   /maskguard:window remove"
    if sys.platform != "darwin":
        return "The maskguard window is for Macs only. /maskguard:pad opens the mask pad, which works everywhere."
    if not (ROOT / "src/maskguard/helper.py").exists():
        return "This edition doesn't include the maskguard window. The full edition: github.com/niiutaa/maskguard"
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    try:
        r = subprocess.run([sys.executable, "-m", "maskguard.helper", "remove-menu" if args else "install-menu"], env=env,
                           capture_output=True, text=True, timeout=50, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return "That took too long and was stopped. Please run /maskguard:window again."
    if r.returncode:
        return "That didn't work: " + ((r.stdout + r.stderr).strip().splitlines() or ["no reason given"])[-1][:300]
    if args:
        return "The maskguard window, its shortcuts and the right-click actions are removed. The plugin still masks in the Code tab."
    app = Path(os.environ.get("MASKGUARD_APPS_DIR", "~/Applications")).expanduser() / "maskguard.app"
    if not (app / "Contents/MacOS/maskguard").exists():
        return ("Apple's free command line tools are needed to build the window. Install them by running this in Terminal:\n"
                "  xcode-select --install\nThen run /maskguard:window again. Until then you have a simpler maskguard app: copy text, "
                f"open {app}, and paste the masked text.")
    if not os.environ.get("MASKGUARD_NO_UI"):
        subprocess.run(["open", str(app)], capture_output=True, timeout=10)
    return ("The maskguard window is installed: look for the shield in the menu bar.\n"
            "  ⌃⌥M (Control+Option+M) opens it over any app. Type there, press Enter, then ⌘V in the AI app.\n"
            "  Copy an AI's reply and press ⌃⌥M to read it with the real values.\n"
            "  In Finder, right-click a file and choose “Mask file with maskguard”.\n"
            "What you type directly into Claude chat or another AI app is not masked.")


def inapp_command(cmd: str, rest: str, args: list[str], sid: str) -> str:
    if cmd in ("mask-file", "restore-file"):
        return file_command(cmd, args)
    if cmd == "help":
        return ("maskguard commands (run on your computer; nothing is sent):\n"
                "  /maskguard:status              what is protected in this session\n"
                "  /maskguard:preview <text>      show how text would be masked\n"
                "  /maskguard:vault [--reveal]    placeholders in this session (values only with --reveal)\n"
                "  /maskguard:add-term <text> [--type T]   always mask this text\n"
                "  /maskguard:allow <text>        never mask this text\n"
                "  /maskguard:forget [--all]      delete this session's (or every session's) stored values\n"
                "  /maskguard:business on|off     disguise money amounts, so that Claude can still analyse them\n"
                "  /maskguard:mask-file <file>    make a masked copy to attach in Claude chat\n"
                "  /maskguard:restore-file <file> put real values back into a file from Claude chat\n"
                "  /maskguard:window [remove]     install the Mac window for Claude chat, ChatGPT and other apps\n"
                "  /maskguard:pad                 open the mask pad for Claude chat")
    if cmd == "window":
        return window_command(args)
    if cmd == "pad":
        if PAD_URL:
            first = (f"The mask pad is open in your browser. If you don't see it: {PAD_URL}" if open_page(PAD_URL)
                     else f"Open the mask pad: {PAD_URL}")
            return f"{first}\nType or paste your text there, click Copy masked text, and paste that into chat."
        return f"The mask pad is the file {ROOT / 'pad' / 'maskpad.html'}: open it in your browser, or see the README."
    if cmd == "business":
        want = {"on": True, "off": False}.get(" ".join(args).lower()) if args else None
        if args and want is None:
            return "usage: /maskguard:business on   or   /maskguard:business off"
        r = call({"op": "business", "session": sid, "on": want})
        if want:
            mark = business_mark(sid)
            mark.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            mark.touch(mode=0o600)
        if r["on"]:
            return ("Business mode is on in this session.\n"
                    "Money amounts in your messages and files reach Claude multiplied by a secret number, and the company's name in a "
                    "report's title is hidden. You see the real amounts in the reply, underlined.\n"
                    f"Amounts disguised so far: {r['figures']}\n"
                    "Claude still sees percentages, counts and the rest of the text, and anyone who knows one real amount can work out "
                    "the others. Check important figures against your file.")
        return ("Business mode is off in this session: Claude sees money amounts as they are."
                + (" The ones already disguised are still turned back in replies. For another report, start a new session, or Claude "
                   "could compare the two." if r["used"] else " Turn it on with /maskguard:business on, before you share a report."))
    if cmd == "preview":
        if not rest.strip():
            return "usage: /maskguard:preview <text>"
        r = call({"op": "preview", "session": sid, "text": rest})
        if not r["items"]:
            return "Nothing to hide in that text. (Preview only, nothing was sent.)"
        return preview_message(r["masked"], r["items"])
    if cmd == "status":
        r = call({"op": "status", "session": sid})
        s = r.get("this_session") or {}
        vault = s.get("vault") or {}
        b = call({"op": "business", "session": sid})
        return "\n".join([
            "maskguard: in-app mode ✓ (masking runs on this computer, in this session)",
            f"this session: {sum(vault.values())} private value(s) hidden from Claude "
            f"{'(' + ', '.join(f'{k} {v}' for k, v in vault.items()) + ')' if vault else ''}".rstrip(),
            *([f"business mode: {'on' if b['on'] else 'off'}, {b['figures']} money amount(s) disguised"] if b["used"] else []),
            f"prompts stopped and masked: {s.get('prompts_blocked', 0)}   tool outputs masked: "
            f"{s.get('tool_outputs_masked', 0)}   tool inputs restored: {s.get('tool_inputs_restored', 0)}",
            ("values kept in: your macOS Keychain (encrypted), deleted "
             + (f"{r['keep_days']:g} days after a session's last use" if r["keep_days"] > 0 else "when a session ends")
             + f"; {r['stored_sessions']} session(s) stored" if r["storage"] == "keychain"
             else "values kept in: memory only (lost if maskguard restarts)"),
            *([f"⚠️ Keychain problem, working from memory: {r['store_error']}"] if r.get("store_error") else []),
            "detectors on: " + ", ".join(r["detectors_on"]),
        ])
    if cmd == "vault":
        items = call({"op": "vault", "session": sid})["items"]
        if not items:
            return "No values hidden in this session yet."
        if "--reveal" in args:
            return "\n".join(f"{i['placeholder']}  =  {show(i['value'], 120)}" for i in items)
        return "\n".join(i["placeholder"] for i in items) + "\n(add --reveal to see the values; shown only to you)"
    if cmd == "forget":
        r = call({"op": "forget", "session": sid, "all": "--all" in args})
        for m in (business_mark(sid).parent.glob("*") if "--all" in args else [business_mark(sid)]):
            m.unlink(missing_ok=True)
        return ("Deleted the stored values of every session." if "--all" in args else
                "Deleted this session's stored values. Placeholders already in the conversation can no longer be "
                "turned back into real values.")
    if cmd in ("add-term", "allow"):
        args, t = _type_arg(args)
        term = " ".join(args).strip()
        if not term:
            return f"usage: /maskguard:{cmd} <text>" + (" [--type TYPE]" if cmd == "add-term" else "")
        if cmd == "add-term":
            call({"op": "add_term", "term": term, "type": t or "CUSTOM"})
            return f"Will always mask {term!r} (as {(t or 'CUSTOM').upper()}). Saved to ~/.maskguard/dictionary.toml."
        call({"op": "allow", "term": term})
        return f"Will never mask {term!r}. Saved to ~/.maskguard/dictionary.toml."
    return f"unknown command {cmd!r}"


def run_local_command(prompt: str, sid: str) -> str:
    head, rest = (prompt.split(None, 1) + [""])[:2]
    cmd = head.split(":", 1)[1].strip().lower()
    if cmd not in COMMANDS:
        return f"unknown maskguard command {cmd!r}. Try /maskguard:help"
    try:
        args = shlex.split(rest)
    except ValueError:
        args = rest.split()
    if cmd in INAPP_COMMANDS and not proxy_routed():
        try:
            out = inapp_command(cmd, rest, args, sid)
        except (Unavailable, OSError, ValueError) as e:
            out = f"maskguard is not available: {e}"
        return out[:MAX_REASON]
    if cmd in PROXY_COMMANDS and not (ROOT / "scripts" / "maskguard").exists():
        return (f"/maskguard:{cmd} belongs to the terminal proxy, which this edition doesn't include. "
                "In the Code tab maskguard already masks automatically; see /maskguard:help. "
                "The full edition with the proxy: github.com/niiutaa/maskguard")
    if cmd == "setup":  # pip can take minutes: run detached, report where to look
        HOME.mkdir(parents=True, exist_ok=True)
        log = open(HOME / "setup.log", "w")
        subprocess.Popen([str(ROOT / "scripts" / "maskguard"), "setup", *args], stdout=log, stderr=log,
                         stdin=subprocess.DEVNULL, start_new_session=True)
        return ("Setup started in the background: installing pinned Python packages into ~/.maskguard/venv "
                "(1–3 minutes; longer with --ner). Progress: ~/.maskguard/setup.log. Then run /maskguard:start.")
    argv = [str(ROOT / "scripts" / "maskguard"), cmd, *args, "--plain"]
    if cmd == "review":
        argv.append("--once")
    if cmd == "preview" and rest:
        argv = [str(ROOT / "scripts" / "maskguard"), "preview", "--plain", rest]  # keep text verbatim
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=25, stdin=subprocess.DEVNULL)
        out = (r.stdout + r.stderr).strip() or "(no output)"
    except subprocess.TimeoutExpired:
        out = "maskguard command timed out"
    if len(out) > MAX_REASON:
        out = out[:MAX_REASON] + "\n… (truncated; run `maskguard review` in a terminal for the full view)"
    return out


# ---------------------------------------------------------------------------
# events
# ---------------------------------------------------------------------------
def withhold(obj):
    """Replace every string with a notice (used when tool output can't be masked)."""
    note = "[maskguard: this output was withheld because it could not be masked]"
    if isinstance(obj, str):
        return note
    if isinstance(obj, list):
        return [withhold(x) for x in obj]
    if isinstance(obj, dict):
        return {k: withhold(v) for k, v in obj.items()}
    return obj


def document_input(tool_input: dict, sid: str) -> dict | None:
    """Read of a PDF/Office file -> Read of its masked text; denied when it can't be checked."""
    try:
        out = masked_document(tool_input["file_path"], sid)
    except Exception as e:
        why = str(e) if type(e).__name__ == "FileMaskError" else "maskguard couldn't read it"
        emit({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny",
            "permissionDecisionReason": f"maskguard blocked this file because it can't be checked for private data: {why}. "
                                        "Tell the user; don't try to read it another way."}})
    if out is None:
        return None
    return {**{k: v for k, v in tool_input.items() if k != "pages"}, "file_path": out}


def main() -> None:
    global CWD
    data = json.load(sys.stdin)
    CWD = data.get("cwd")
    event = data.get("hook_event_name")
    sid = data.get("session_id") or "default"
    mode = hook_mode()

    if event == "UserPromptSubmit":
        prompt = without_app_text(data.get("prompt") or "").strip()
        if prompt.lower().startswith("/maskguard:"):
            emit({"decision": "block", "reason": TAG + "\n" + run_local_command(prompt, sid),
                  "hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "suppressOriginalPrompt": True}})
        if mode == "off" or proxy_routed():
            sys.exit(0)
        if mode in ("block", "warn"):
            problem = routing_problem()
            if problem is None:
                sys.exit(0)
            if mode == "warn":
                emit({"systemMessage": f"maskguard WARNING: {problem}. This prompt is NOT being masked."})
            emit({"decision": "block", "reason": f"maskguard blocked this prompt: {problem}.{desktop_note()}"})
        try:
            text, files = detach_files(data.get("prompt") or "", sid)
            r = call({"op": "mask_prompt", "session": sid, "text": text})
        except (Unavailable, OSError, ValueError) as e:
            emit({"decision": "block", "reason": f"{TAG}\nmaskguard could not check this prompt, so it was NOT "
                                                 f"sent ({e}). Try again; /maskguard:status shows what's wrong.",
                  "hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "suppressOriginalPrompt": True}})
        if not r["items"] and not files:
            if business_mark(sid).exists() and call({"op": "business", "session": sid})["used"]:
                emit({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": business_note()}})
            sys.exit(0)
        masked = without_app_text(r["masked"])  # after masking, so everything that arrived was checked
        copied = copy_to_clipboard(masked)
        emit({"decision": "block", "reason": blocked_prompt_message(masked, r["items"], copied, files),
              "systemMessage": blocked_prompt_notice(r["items"], copied),
              "hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "suppressOriginalPrompt": True}})

    if mode == "off" or event not in ("SessionStart", "PreToolUse", "PostToolUse", "MessageDisplay", "SessionEnd"):
        sys.exit(0)
    if event == "SessionEnd":
        try:
            _call({"op": "end", "session": sid}, 3)
        except Exception:
            pass
        shutil.rmtree(masked_copy_dir(sid), ignore_errors=True)
        sys.exit(0)
    if proxy_routed():
        sys.exit(0)

    if mode in ("block", "warn"):
        if event != "PreToolUse":
            sys.exit(0)
        problem = routing_problem()
        if problem is None:
            sys.exit(0)
        if mode == "warn":
            emit({"systemMessage": f"maskguard WARNING: {problem}. Tool output will NOT be masked."})
        emit({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                     "permissionDecisionReason": f"maskguard: {problem}"}})

    # ---- in-app mode ----
    if event == "SessionStart":
        call({"op": "ping"})  # start the local process early
        emit({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": SESSION_CONTEXT}})

    if event == "PreToolUse":
        tool_input = data.get("tool_input")
        read_path = tool_input.get("file_path") if (data.get("tool_name") == "Read"
                                                    and isinstance(tool_input, dict)) else None
        raw = json.dumps(tool_input, ensure_ascii=False)
        has_ph = "<<" in raw or "¤" in raw or business_mark(sid).exists()
        if data.get("tool_name") in TO_CLAUDE or (data.get("tool_name") == "SendMessage" and not str(
                (tool_input or {}).get("to", "")).startswith("local_")):
            sys.exit(0)  # the text goes to Claude again: its placeholders stay
        if not has_ph and not isinstance(read_path, str):
            sys.exit(0)
        if not has_ph:
            doc = document_input(tool_input, sid)
            if doc:
                emit({"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": doc}})
            sys.exit(0)
        try:
            r = call({"op": "unmask_obj", "session": sid, "obj": tool_input,
                      "tool": data.get("tool_name"), "call": data.get("tool_use_id"),
                      **({"handoff": SESSION_TEXT} if TO_SESSION.fullmatch(data.get("tool_name") or "") else {})})
        except (Unavailable, OSError, ValueError) as e:
            emit({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                         "permissionDecisionReason": f"maskguard could not restore the real "
                                                                     f"values for this tool call ({e})."}})
        if r["unknown"]:
            emit({"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "permissionDecision": "deny",
                "permissionDecisionReason": "maskguard doesn't know the real value for " + ", ".join(r["unknown"])
                + " (its memory was reset, e.g. after a restart). Ask the user to provide the value again."}})
        if r.get("disguised"):
            emit({"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "permissionDecision": "deny",
                "permissionDecisionReason": "maskguard business mode: this command saves a file with disguised amounts, so the user's "
                                            "file would contain wrong numbers. Write each amount with ¤ in front (¤14.602, also in "
                                            "code): the real ones are then saved."}})
        obj = document_input(r["obj"], sid) if isinstance(read_path, str) else None
        if r["changed"] or obj:
            emit({"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": obj or r["obj"]}})
        sys.exit(0)

    if event == "PostToolUse":
        resp = data.get("tool_response")
        if resp is None:
            sys.exit(0)
        try:
            r = call({"op": "mask_obj", "session": sid, "obj": resp, "tool": data.get("tool_name"),
                      "input": data.get("tool_input"), "call": data.get("tool_use_id")})
        except Exception:
            emit({"hookSpecificOutput": {"hookEventName": "PostToolUse", "updatedToolOutput": withhold(resp)}})
        if r["count"]:
            emit({"hookSpecificOutput": {"hookEventName": "PostToolUse", "updatedToolOutput": r["obj"],
                                         **({"additionalContext": business_note()} if r.get("business") and "¤" in json.dumps(
                                             r["obj"], ensure_ascii=False) else {})}})
        sys.exit(0)

    if event == "MessageDisplay":
        delta = data.get("delta") or ""
        if not any(x in delta for x in ("<<", "```", "~~~", "¤")) and not business_mark(sid).exists():
            sys.exit(0)  # nothing to reveal, and no code fence to keep track of
        try:
            r = call({"op": "reveal", "session": sid, "text": delta, "message": str(data.get("message_id", "")),
                      "final": bool(data.get("final")), "style": setting("reveal_style", "underline")}, 5)
        except Exception:
            sys.exit(0)  # the placeholders are shown as they are
        if r["changed"]:
            emit({"hookSpecificOutput": {"hookEventName": "MessageDisplay", "displayContent": r["text"]}})
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:  # fail closed
        sys.stderr.write(f"maskguard hook error ({type(e).__name__}); blocking to be safe\n")
        sys.exit(2)
