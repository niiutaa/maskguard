import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

GUARD = Path(__file__).resolve().parent.parent / "hooks" / "guard.py"


def run(home, payload, env_extra=None, raw=None):
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_BASE_URL"}
    env["MASKGUARD_HOME"] = str(home)
    env["MASKGUARD_PYTHON"] = sys.executable
    env.update(env_extra or {})
    r = subprocess.run([sys.executable, str(GUARD)], input=raw if raw is not None else json.dumps(payload),
                       capture_output=True, text=True, env=env, timeout=60)
    return r.returncode, (json.loads(r.stdout) if r.stdout.strip() else None), r.stderr


@pytest.fixture
def home(tmp_path):
    """Proxy-only mode (hook_mode = "block"): the hooks require the maskguard proxy."""
    h = tmp_path / "mg"
    h.mkdir()
    (h / "config.toml").write_text('hook_mode = "block"\n')
    return h


@pytest.fixture
def health_server(home):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            b = json.dumps({"ok": True, "service": "maskguard"}).encode()
            self.send_response(200)
            self.send_header("content-length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    (home / "runtime.json").write_text(json.dumps({"proxy_url": url, "control_port": 1, "token": "x", "pid": 1}))
    yield url
    srv.shutdown()


def test_blocks_prompt_when_proxy_down(home):
    code, out, _ = run(home, {"hook_event_name": "UserPromptSubmit", "prompt": "hello"})
    assert code == 0 and out["decision"] == "block" and "not running" in out["reason"]


def test_denies_tools_when_proxy_down(home):
    code, out, _ = run(home, {"hook_event_name": "PreToolUse", "tool_name": "Read", "tool_input": {}})
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_blocks_when_running_but_not_routed(home, health_server):
    code, out, _ = run(home, {"hook_event_name": "UserPromptSubmit", "prompt": "hello"},
                       {"ANTHROPIC_BASE_URL": "https://api.anthropic.com"})
    assert out["decision"] == "block" and "not routed" in out["reason"]


def test_allows_when_routed(home, health_server):
    code, out, _ = run(home, {"hook_event_name": "UserPromptSubmit", "prompt": "hello"},
                       {"ANTHROPIC_BASE_URL": health_server.replace("127.0.0.1", "localhost") + "/"})
    assert code == 0 and out is None
    code, out, _ = run(home, {"hook_event_name": "PreToolUse", "tool_name": "Bash"},
                       {"ANTHROPIC_BASE_URL": health_server})
    assert code == 0 and out is None


def test_warn_mode(home):
    (home / "config.toml").write_text('hook_mode = "warn"\n')
    code, out, _ = run(home, {"hook_event_name": "UserPromptSubmit", "prompt": "hello"})
    assert "decision" not in out and "WARNING" in out["systemMessage"]


def test_slash_command_runs_locally_and_is_blocked(home):
    code, out, _ = run(home, {"hook_event_name": "UserPromptSubmit",
                              "prompt": "/maskguard:preview mail jane.doe@example.com now"})
    assert out["decision"] == "block"
    assert out["hookSpecificOutput"]["suppressOriginalPrompt"] is True
    assert "mail 🔒<<EMAIL_1>> now" in out["reason"] and "Nothing was sent" in out["reason"]


def test_crash_fails_closed(home):
    code, out, err = run(home, None, raw="not json")
    assert code == 2 and "blocking" in err


def test_off_mode(home):
    (home / "config.toml").write_text('hook_mode = "off"\n')
    for ev in ({"hook_event_name": "UserPromptSubmit", "prompt": "hello"},
               {"hook_event_name": "PreToolUse", "tool_name": "Read"}):
        code, out, _ = run(home, ev)
        assert code == 0 and out is None


def test_desktop_app_gets_explanation(home):
    code, out, _ = run(home, {"hook_event_name": "UserPromptSubmit", "prompt": "hello"},
                       env_extra={"CLAUDE_CODE_ENTRYPOINT": "claude-desktop"})
    assert out["decision"] == "block" and "desktop app" in out["reason"] and 'hook_mode = \"mask\"' in out["reason"]


def test_command_fallbacks_never_echo_arguments():
    cmds = Path(__file__).resolve().parent.parent / "commands"
    files = list(cmds.glob("*.md"))
    assert len(files) == 16
    for f in files:
        assert "$ARGUMENTS" not in f.read_text() and "!`" not in f.read_text(), f.name


def test_no_top_level_bin_folder():
    assert not (Path(__file__).resolve().parent.parent / "bin").exists()
