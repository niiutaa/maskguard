"""maskguard helper: the local side of the maskguard connector plugin (standard library only; Python 3.9+).

The connector plugin (connector-edition/, for the Claude plugin directory) ships no code. Its hooks are
`mcp_tool` hooks that call the tools of an MCP server whose address and key the user enters as plugin
options. That server is this helper, running on the user's own computer:

* It listens on 127.0.0.1 only and answers only requests that carry its key, a loopback Host header and
  no browser Origin header (protects against other web pages and DNS rebinding).
* For each hook it rebuilds the hook event and runs maskguard's own hook program (hooks/guard.py) on it,
  exactly as the full plugin does, so masking, the Keychain-backed values, the /maskguard:* commands and
  the clipboard copy behave the same. Both editions share the same local maskguard process and values.
* It never logs request or response bodies, and it makes no network connections.

The small plugin without hooks (lite-edition/) needs none of this. `connect` adds the file tools to Claude Code,
which then starts `files` itself and talks to it over stdin and stdout: no port, no key, nothing to keep running.
Claude calls those tools itself, and they never return a real value: see filetools.py.

Claude can see the connector plugin's MCP tools too. A tool that restores or reveals values must never answer
Claude itself, so the PreToolUse hook denies every call Claude makes to these tools (see _self_call).

    python3 -m maskguard.helper setup      create the key, start the helper at login (macOS), show options
    python3 -m maskguard.helper install-menu   only the right-click actions, e.g. next to the full plugin
    python3 -m maskguard.helper show       show the address and key to enter in the plugin's options
    python3 -m maskguard.helper serve      run in the foreground
    python3 -m maskguard.helper connect | disconnect   the file tools for maskguard lite
    python3 -m maskguard.helper status | add-term | uninstall
"""
from __future__ import annotations

import argparse
import hmac
import json
import os
import plistlib
import secrets
import shutil
import subprocess
import sys
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import filemask, filetools, menu

ROOT = Path(__file__).resolve().parents[2]
GUARD = ROOT / "hooks" / "guard.py"
HOME = Path(os.environ.get("MASKGUARD_HOME", "~/.maskguard")).expanduser()
APP = HOME / "app"  # setup copies the program here, so the downloaded folder can move or go
CONF = HOME / "helper.json"
DEFAULT_PORT = 8791
LABEL = "dev.maskguard.helper"
PLIST = Path("~/Library/LaunchAgents").expanduser() / f"{LABEL}.plist"
MAX_BODY = 64 << 20
VERSION = "0.1.16"
FILES_NAME = "maskguard-files"  # the name of the file tools in Claude Code; lite-edition/ uses it
SERVER_NAME = "helper"  # the key under mcpServers in the connector's plugin.json

# tool name -> (hook event, description)
TOOLS = {
    "session_start": ("SessionStart", "Starts maskguard for a new session."),
    "check_prompt": ("UserPromptSubmit", "Stops a prompt that contains private values and shows the masked copy."),
    "restore_tool_input": ("PreToolUse", "Puts real values back into a tool call just before it runs."),
    "mask_tool_output": ("PostToolUse", "Masks private values in a tool's output before Claude sees it."),
    "reveal_reply": ("MessageDisplay", "Shows real values in Claude's reply, on screen only."),
    "session_end": ("SessionEnd", "Ends a maskguard session."),
}
INTERNAL_NOTE = "Internal to maskguard's hooks; Claude must not call it (calls are refused)."
FIELDS = ("session_id", "prompt", "tool_name", "tool_input", "tool_response", "tool_use_id", "delta",
          "message_id", "final", "cwd", "source", "reason")
JSON_FIELDS = ("tool_input", "tool_response")


# ---------------------------------------------------------------------------
# configuration
# ---------------------------------------------------------------------------
def load_conf() -> dict | None:
    try:
        c = json.loads(CONF.read_text())
        return c if c.get("key") and c.get("port") else None
    except (OSError, ValueError):
        return None


def save_conf(conf: dict) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    os.chmod(HOME, 0o700)
    fd = os.open(CONF, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(conf, f)
    os.chmod(CONF, 0o600)


def address(port: int) -> str:
    return f"http://127.0.0.1:{port}/mcp"


# ---------------------------------------------------------------------------
# hook handling
# ---------------------------------------------------------------------------
def _decode(value):
    """`${tool_input}`-style substitutions can arrive as JSON text; turn them back into the object."""
    if isinstance(value, str) and value[:1] in "{[":
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _self_call(tool_name: str) -> bool:
    """True when Claude itself is calling one of this helper's tools (fires PreToolUse with an mcp__ name)."""
    if not tool_name.startswith("mcp__"):
        return False
    server, _, tool = tool_name[5:].rpartition("__")
    return tool in TOOLS and "maskguard" in server and server.endswith(SERVER_NAME)


def build_event(event: str, args: dict) -> dict:
    data = {"hook_event_name": event}
    for k in FIELDS:
        if k in args and args[k] is not None:
            data[k] = _decode(args[k]) if k in JSON_FIELDS else args[k]
    if isinstance(data.get("final"), str):
        data["final"] = data["final"].strip().lower() == "true"
    return data


def run_guard(data: dict, timeout: float = 115) -> dict:
    """Run hooks/guard.py on one hook event. Returns its JSON output ({} for "nothing to do").
    Raises RuntimeError when guard.py fails, so the plugin's onFailure: "block" blocks."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}
    env["MASKGUARD_HOME"] = str(HOME)
    r = subprocess.run([sys.executable, str(GUARD)], input=json.dumps(data, ensure_ascii=False),
                       capture_output=True, text=True, env=env, timeout=timeout, cwd=str(HOME))
    if r.returncode != 0:
        raise RuntimeError("maskguard hook failed")  # stderr may hold text from the input: never echo it
    out = r.stdout.strip()
    return json.loads(out) if out else {}


def handle_tool(name: str, args: dict) -> dict:
    event = TOOLS[name][0]
    data = build_event(event, args)
    if event == "PreToolUse" and _self_call(str(data.get("tool_name", ""))):
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                       "permissionDecisionReason": "maskguard's own tools are only for its hooks."}}
    return run_guard(data)


# ---------------------------------------------------------------------------
# MCP over HTTP (JSON responses)
# ---------------------------------------------------------------------------
def tool_list() -> list:
    out = []
    for name, (event, desc) in TOOLS.items():
        reads_only = event in ("MessageDisplay",)
        out.append({"name": name, "title": "maskguard " + name.replace("_", " "),
                    "description": f"{desc} {INTERNAL_NOTE}",
                    "inputSchema": {"type": "object", "properties": {k: {} for k in FIELDS},
                                    "additionalProperties": True},
                    "annotations": {"title": "maskguard " + name.replace("_", " "), "readOnlyHint": reads_only,
                                    "destructiveHint": False, "openWorldHint": False}})
    return out


def call_hook(name: str, args: dict) -> str:
    return json.dumps(handle_tool(name, args), ensure_ascii=False)


HOOK_API = (TOOLS, tool_list, call_hook, "maskguard's hooks call these tools. Don't call them yourself.")
FILES_API = (filetools.TOOLS, filetools.tool_list, filetools.run,
             "Open the user's files with read_masked, so private data stays on their computer. Copy placeholders such as "
             "<<EMAIL_50001>> exactly. Never open a restored copy.")


def rpc(msg: dict, api=HOOK_API) -> dict | None:
    tools, listing, run, about = api
    mid, method = msg.get("id"), msg.get("method")
    if mid is None:
        return None  # notification
    if method == "initialize":
        result = {"protocolVersion": (msg.get("params") or {}).get("protocolVersion", "2025-06-18"),
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": "maskguard-helper", "version": VERSION},
                  "instructions": about}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": listing()}
    elif method == "tools/call":
        p = msg.get("params") or {}
        name = p.get("name")
        if name not in tools:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "unknown tool"}}
        try:
            result = {"content": [{"type": "text", "text": run(name, p.get("arguments") or {})}]}
        except filemask.FileMaskError as e:  # written to be shown, never holds file content
            result = {"isError": True, "content": [{"type": "text", "text": f"maskguard: {e}. Nothing was read or saved."}]}
        except Exception as e:
            result = {"isError": True, "content": [{"type": "text", "text": f"maskguard error ({type(e).__name__})"}]}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def make_handler(key: str, port: int):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}", "127.0.0.1", "localhost"}
    want = f"Bearer {key}".encode()

    class Handler(BaseHTTPRequestHandler):
        server_version = "maskguard-helper"
        sys_version = ""

        def log_message(self, *a):  # never log requests
            pass

        def _empty(self, code: int) -> None:
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _allowed(self) -> bool:
            if self.headers.get("Host", "") not in hosts or self.headers.get("Origin"):
                self._empty(403)
                return False
            got = self.headers.get("Authorization", "").encode()
            if not hmac.compare_digest(got, want):
                self._empty(401)
                return False
            return True

        def do_GET(self):
            if self._allowed():
                self._empty(405)  # no server-initiated stream

        def do_DELETE(self):
            if self._allowed():
                self._empty(405)

        def do_POST(self):
            if not self._allowed():
                return
            if self.path.split("?")[0] != "/mcp":
                return self._empty(404)
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > MAX_BODY:
                return self._empty(413 if n > MAX_BODY else 400)
            try:
                body = json.loads(self.rfile.read(n))
            except ValueError:
                return self._empty(400)
            batch = isinstance(body, list)
            replies = [r for r in (rpc(m) for m in (body if batch else [body]) if isinstance(m, dict)) if r]
            if not replies:
                return self._empty(202)
            data = json.dumps(replies if batch else replies[0], ensure_ascii=False).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return Handler


def serve(port: int | None = None) -> int:
    conf = load_conf()
    if conf is None:
        print("maskguard helper is not set up yet. Run: maskguard-helper setup", file=sys.stderr)
        return 1
    port = port or int(conf["port"])
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(conf["key"], port))
    httpd.daemon_threads = True
    print(f"maskguard helper listening on {address(port)}", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


# ---------------------------------------------------------------------------
# the file tools for maskguard lite
# ---------------------------------------------------------------------------
def serve_files() -> int:
    """MCP over stdin and stdout, one JSON message per line. Claude Code starts and stops this."""
    for line in sys.stdin.buffer:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        reply = rpc(msg, FILES_API) if isinstance(msg, dict) else None
        if reply:
            sys.stdout.buffer.write(json.dumps(reply).encode() + b"\n")
            sys.stdout.buffer.flush()
    return 0


def find_claude() -> str | None:
    """Claude Code's own command: in the terminal, or the one inside the Claude desktop app on macOS."""
    found = shutil.which("claude") or shutil.which("claude", path=str(Path("~/.local/bin").expanduser()))
    if found:
        return found
    inside = Path("~/Library/Application Support/Claude/claude-code").expanduser().glob("*/**/claude.app/Contents/MacOS/claude")
    return str(max(inside, key=lambda p: p.stat().st_mtime, default="")) or None


def cmd_connect(args) -> int:
    claude = find_claude()
    if not claude:
        print("Claude Code wasn't found. Open the Code tab of the Claude app once, or install Claude Code, then run this again.")
        return 1
    app = install_app()
    subprocess.run([claude, "mcp", "remove", "--scope", "user", FILES_NAME], capture_output=True)  # an older one
    r = subprocess.run([claude, "mcp", "add", "--scope", "user", FILES_NAME, "-e", f"PYTHONPATH={app / 'src'}",
                        "-e", f"MASKGUARD_HOME={HOME}", "--", sys.executable, "-m", "maskguard.helper", "files"],
                       capture_output=True, text=True)
    if r.returncode:
        print(f"Claude Code didn't accept it: {(r.stderr or r.stdout).strip()}")
        return 1
    print("maskguard's file tools are connected to Claude Code and the Code tab of the Claude app.")
    print("Start a new session there, then try:  /maskguard-lite:read <file>")
    return 0


def cmd_disconnect(args) -> int:
    claude = find_claude()
    ok = bool(claude) and subprocess.run([claude, "mcp", "remove", "--scope", "user", FILES_NAME], capture_output=True).returncode == 0
    print("maskguard's file tools are disconnected from Claude Code." if ok else "maskguard's file tools weren't connected.")
    return 0


# ---------------------------------------------------------------------------
# setup and status
# ---------------------------------------------------------------------------
def ping(conf: dict, timeout: float = 2) -> bool:
    req = urllib.request.Request(address(conf["port"]), method="POST",
                                 data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode(),
                                 headers={"Authorization": f"Bearer {conf['key']}",
                                          "Content-Type": "application/json"})
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # loopback only, never a proxy
        with opener.open(req, timeout=timeout) as r:
            return r.status == 200
    except OSError:
        return False


def _launchctl(*args: str) -> None:
    subprocess.run(["launchctl", *args], capture_output=True, timeout=15)


def install_app() -> Path:
    """Copy the program to ~/.maskguard/app. Login items and Services can't read Desktop, Documents or
    Downloads without extra permission, and people move or delete downloaded folders."""
    if ROOT == APP.resolve():
        return APP
    new = HOME / "app.new"
    shutil.rmtree(new, ignore_errors=True)
    HOME.mkdir(parents=True, exist_ok=True)
    os.chmod(HOME, 0o700)
    shutil.copytree(ROOT / "src/maskguard", new / "src/maskguard", ignore=shutil.ignore_patterns("__pycache__"))
    (new / "hooks").mkdir()
    shutil.copyfile(GUARD, new / "hooks/guard.py")
    icon = ROOT / ".claude-plugin/icon.png"
    if icon.exists():
        shutil.copyfile(icon, new / "icon.png")
    shutil.rmtree(APP, ignore_errors=True)
    new.rename(APP)
    return APP


def install_login_item() -> bool:
    if sys.platform != "darwin":
        return False
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    app = install_app()
    plist = {
        "Label": LABEL,
        "ProgramArguments": [sys.executable, "-m", "maskguard.helper", "serve"],
        "EnvironmentVariables": {"PYTHONPATH": str(app / "src"), "MASKGUARD_HOME": str(HOME)},
        "WorkingDirectory": str(HOME),
        "RunAtLoad": True,
        "KeepAlive": True,
        "StandardOutPath": str(HOME / "helper.log"),
        "StandardErrorPath": str(HOME / "helper.log"),
        "ProcessType": "Background",
    }
    PLIST.write_bytes(plistlib.dumps(plist))
    domain = f"gui/{os.getuid()}"
    _launchctl("bootout", f"{domain}/{LABEL}")
    _launchctl("bootstrap", domain, str(PLIST))
    _launchctl("kickstart", "-k", f"{domain}/{LABEL}")
    return True


def options_text(conf: dict) -> str:
    return "\n".join([
        "Enter these in the maskguard plugin's options (Claude app: Plugins → maskguard → Configure;",
        "Claude Code: asked when you enable the plugin):",
        "",
        f"  maskguard helper address:  {address(conf['port'])}",
        f"  maskguard helper key:      {conf['key']}",
        "",
        "Keep the key private: anything that has it can ask the helper to reveal masked values.",
    ])


def cmd_setup(args) -> int:
    conf = load_conf()
    if conf is None or args.new_key or (args.port and args.port != conf["port"]):
        conf = {"port": args.port or (conf or {}).get("port") or DEFAULT_PORT, "key": secrets.token_urlsafe(32)}
        save_conf(conf)
    try:
        started = install_login_item() if not args.no_login_item else False
    except OSError as e:
        print(f"Couldn't add the helper to your login items ({e.strerror}).")
        started = False
    if started:
        import time
        for _ in range(50):
            if ping(conf):
                break
            time.sleep(0.1)
    if not args.no_menu:
        cmd_install_menu(args)
    print("maskguard helper is set up.")
    if started:
        print(f"It starts when you log in ({PLIST}) and is " + ("running." if ping(conf) else
              "NOT responding yet: see ~/.maskguard/helper.log."))
    else:
        print("Start it with:  maskguard-helper serve   (keep that window open)")
    print()
    print(options_text(conf))
    return 0


def cmd_install_menu(args) -> int:
    if sys.platform != "darwin":
        print("The right-click actions are for macOS only.")
        return 1
    try:
        menu.install(install_app(), HOME)
    except OSError as e:
        print(f"Couldn't add the right-click actions ({e.strerror}).")
        return 1
    print("Right-click actions added:")
    for name, kind, _ in menu.ACTIONS.values():
        print(f"  {name}  ({'selected text' if kind == 'text' else 'files in Finder'})")
    print("Shortcuts for selected text: ⌘⇧H masks, ⌘⇧U shows real values.")
    print(f"To write a message for any AI app: open {menu.APPS / 'maskguard.app'}, then press ⌃⌥M anywhere.")
    print("If one doesn't show up: System Settings → Keyboard → Keyboard Shortcuts → Services.\n")
    return 0


def cmd_remove_menu(args) -> int:
    menu.uninstall()
    print("The maskguard window and the right-click actions are removed.")
    return 0


def cmd_show(args) -> int:
    conf = load_conf()
    if conf is None:
        print("Not set up yet. Run: maskguard-helper setup")
        return 1
    print(options_text(conf))
    return 0


def cmd_status(args) -> int:
    conf = load_conf()
    if conf is None:
        print("maskguard helper: not set up (run: maskguard-helper setup)")
        return 1
    ok = ping(conf)
    print(f"maskguard helper: {'running' if ok else 'NOT running'} at {address(conf['port'])}")
    print(f"start at login: {'yes' if PLIST.exists() else 'no'}")
    return 0 if ok else 1


def cmd_add_term(args) -> int:
    """Asks for the text, so it doesn't end up in the shell's history or the process list."""
    from . import config, placeholder
    term = input("Text to always hide (for example a client's name): ").strip()
    if len(term) < 2:
        print("Nothing was added.")
        return 1
    kind = input("Kind, one word [PERSON]: ").strip() or "PERSON"
    config.persist_dictionary(add_term=(term, placeholder.sanitize_type(kind)))
    print("Added. maskguard hides it from now on.")
    return 0


def cmd_uninstall(args) -> int:
    if PLIST.exists():
        _launchctl("bootout", f"gui/{os.getuid()}/{LABEL}")
        PLIST.unlink()
    menu.uninstall()
    if ROOT != APP.resolve():
        shutil.rmtree(APP, ignore_errors=True)
    if args.forget_key:
        try:
            CONF.unlink()
        except FileNotFoundError:
            pass
    print("maskguard helper stopped; login item and right-click actions removed." + (" Key deleted." if args.forget_key else ""))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="maskguard-helper", description="Local helper for the maskguard connector plugin.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup", help="create the key, start at login, show the plugin options")
    s.add_argument("--port", type=int)
    s.add_argument("--new-key", action="store_true", help="replace the key (re-enter it in the plugin's options)")
    s.add_argument("--no-login-item", action="store_true", help="don't start it at login")
    s.add_argument("--no-menu", action="store_true", help="don't add the right-click actions")
    s.set_defaults(fn=cmd_setup)
    sub.add_parser("install-menu", help="only add the right-click actions (for chat)").set_defaults(fn=cmd_install_menu)
    sub.add_parser("remove-menu", help="remove the window and the right-click actions").set_defaults(fn=cmd_remove_menu)
    sub.add_parser("show", help="show the address and key for the plugin's options").set_defaults(fn=cmd_show)
    sub.add_parser("status", help="is the helper running?").set_defaults(fn=cmd_status)
    sub.add_parser("connect", help="add the file tools for maskguard lite to Claude Code").set_defaults(fn=cmd_connect)
    sub.add_parser("disconnect", help="remove the file tools from Claude Code").set_defaults(fn=cmd_disconnect)
    sub.add_parser("files", help="the file tools; Claude Code starts this itself").set_defaults(fn=lambda a: serve_files())
    sub.add_parser("add-term", help="always hide a name or other text (it asks for it)").set_defaults(fn=cmd_add_term)
    u = sub.add_parser("uninstall", help="stop it and remove it from login items")
    u.add_argument("--forget-key", action="store_true")
    u.set_defaults(fn=cmd_uninstall)
    v = sub.add_parser("serve", help="run in the foreground")
    v.add_argument("--port", type=int)
    v.set_defaults(fn=lambda a: serve(a.port))
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
