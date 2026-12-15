"""The maskguard helper (src/maskguard/helper.py) and the connector edition it serves."""
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
ED = REPO / "connector-edition"
SRC = REPO / "src"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def helper(tmp_path_factory):
    home = tmp_path_factory.mktemp("mg")
    (home / "config.toml").write_text("copy_masked_prompt = false\n[vault]\nkeychain = false\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}
    env.update(MASKGUARD_HOME=str(home), PYTHONPATH=str(SRC))
    port = free_port()
    subprocess.run([sys.executable, "-m", "maskguard.helper", "setup", "--no-login-item", "--no-menu", "--port", str(port)],
                   env=env, check=True, capture_output=True)
    conf = json.loads((home / "helper.json").read_text())
    assert oct((home / "helper.json").stat().st_mode & 0o777) == "0o600"
    proc = subprocess.Popen([sys.executable, "-m", "maskguard.helper", "serve"], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.05)
    yield {"port": port, "key": conf["key"], "home": home}
    proc.terminate()
    proc.wait(10)
    sys.path.insert(0, str(SRC))
    from maskguard import inapp
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
            c.settimeout(2)
            c.connect(str(inapp.socket_path(home)))
            c.sendall(b'{"op":"ping"}\n')
            os.kill(json.loads(c.recv(4096))["pid"], signal.SIGTERM)
    except (OSError, ValueError, KeyError):
        pass


def post(h, body, key=None, host=None, origin=None):
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {key or h['key']}"}
    if host:
        headers["Host"] = host
    if origin:
        headers["Origin"] = origin
    req = urllib.request.Request(f"http://127.0.0.1:{h['port']}/mcp", data=json.dumps(body).encode(),
                                 headers=headers, method="POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=60) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        return e.code, None


def call(h, tool, **args):
    status, r = post(h, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                         "params": {"name": tool, "arguments": args}})
    assert status == 200
    res = r["result"]
    assert not res.get("isError"), res
    return json.loads(res["content"][0]["text"])


# --- access control -----------------------------------------------------------------
def test_wrong_key_is_refused(helper):
    assert post(helper, {"jsonrpc": "2.0", "id": 1, "method": "ping"}, key="nope")[0] == 401


def test_foreign_host_and_browser_origin_are_refused(helper):
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    assert post(helper, ping, host="evil.example:80")[0] == 403
    assert post(helper, ping, origin="https://evil.example")[0] == 403
    assert post(helper, ping)[0] == 200


def test_tools_are_listed_with_titles_and_hints(helper):
    _, r = post(helper, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    tools = {t["name"]: t for t in r["result"]["tools"]}
    assert set(tools) == {"session_start", "check_prompt", "restore_tool_input", "mask_tool_output",
                          "reveal_reply", "session_end"}
    for t in tools.values():
        assert t["title"] and "readOnlyHint" in t["annotations"] and "must not call" in t["description"]


# --- the hooks -----------------------------------------------------------------------
def test_prompt_with_private_data_is_blocked_and_masked(helper):
    out = call(helper, "check_prompt", session_id="s1", prompt="Write to jane.doe@example.com today")
    assert out["decision"] == "block"
    assert "<<EMAIL_1>>" in out["reason"]
    assert out["hookSpecificOutput"]["suppressOriginalPrompt"] is True


def test_clean_prompt_passes(helper):
    assert call(helper, "check_prompt", session_id="s1", prompt="What is a closure?") == {}


@pytest.mark.parametrize("as_text", [False, True])
def test_tool_output_is_masked(helper, as_text):
    resp = {"type": "text", "file": {"filePath": "/tmp/n.txt", "content": "card 4111 1111 1111 1111\n"}}
    out = call(helper, "mask_tool_output", session_id="s2", tool_name="Read",
               tool_response=json.dumps(resp) if as_text else resp)
    masked = out["hookSpecificOutput"]["updatedToolOutput"]
    assert masked["file"]["filePath"] == "/tmp/n.txt"
    assert "4111" not in json.dumps(masked) and "<<CREDIT_CARD_1>>" in masked["file"]["content"]


def test_tool_input_gets_real_values_back(helper):
    call(helper, "check_prompt", session_id="s3", prompt="mail bob@example.org")
    out = call(helper, "restore_tool_input", session_id="s3", tool_name="Write",
               tool_input={"file_path": "/tmp/x", "content": "to: <<EMAIL_1>>"})
    assert out["hookSpecificOutput"]["updatedInput"]["content"] == "to: bob@example.org"


def test_reply_shows_real_values(helper):
    call(helper, "check_prompt", session_id="s4", prompt="mail amy@example.net")
    out = call(helper, "reveal_reply", session_id="s4", message_id="m1", delta="Sent to <<EMAIL_1>>.",
               final="true")
    assert "amy@example.net" in out["hookSpecificOutput"]["displayContent"]


@pytest.mark.parametrize("tool", ["reveal_reply", "restore_tool_input", "check_prompt", "mask_tool_output"])
def test_claude_calling_the_helper_tools_itself_is_denied(helper, tool):
    out = call(helper, "restore_tool_input", session_id="s4", tool_name=f"mcp__plugin_maskguard_helper__{tool}",
               tool_input={"delta": "<<EMAIL_1>>", "session_id": "s4"})
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "amy@example.net" not in json.dumps(out)


def test_other_mcp_tools_are_not_denied(helper):
    out = call(helper, "restore_tool_input", session_id="s4", tool_name="mcp__github__create_issue",
               tool_input={"body": "<<EMAIL_1>>"})
    assert out["hookSpecificOutput"]["updatedInput"]["body"] == "amy@example.net"


def test_local_commands_run_in_the_helper(helper):
    call(helper, "check_prompt", session_id="s5", prompt="mail zed@example.com")
    out = call(helper, "check_prompt", session_id="s5", prompt="/maskguard:vault --reveal")
    assert out["decision"] == "block" and "zed@example.com" in out["reason"]


def test_session_start_adds_context(helper):
    out = call(helper, "session_start", session_id="s6", source="startup")
    assert "placeholders" in out["hookSpecificOutput"]["additionalContext"]


def test_unknown_tool_is_an_error(helper):
    _, r = post(helper, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "x"}})
    assert "error" in r


# --- the connector edition ------------------------------------------------------------
@pytest.fixture(scope="module")
def edition():
    subprocess.run([sys.executable, str(REPO / "tools" / "build_connector_edition.py")], check=True,
                   capture_output=True)
    return ED


def test_connector_ships_no_code(edition):
    for p in edition.rglob("*"):
        if p.is_file():
            assert p.suffix in {".md", ".json", ".png", ""}, p
            if p.suffix != ".png":
                assert not p.read_bytes().startswith(b"#!"), p


def test_connector_hooks_call_the_helper_and_fail_closed(edition):
    sys.path.insert(0, str(SRC))
    from maskguard import helper as hp
    m = json.loads((edition / ".claude-plugin/plugin.json").read_text())
    assert m["name"] == "maskguard" and hp.SERVER_NAME in m["mcpServers"]
    assert m["userConfig"]["helper_key"]["sensitive"] is True
    hooks = json.loads((edition / "hooks/hooks.json").read_text())["hooks"]
    for event, groups in hooks.items():
        h = groups[0]["hooks"][0]
        assert h["type"] == "mcp_tool" and h["server"] == f"plugin:maskguard:{hp.SERVER_NAME}"
        assert hp.TOOLS[h["tool"]][0] == event
        if event in ("UserPromptSubmit", "PreToolUse", "PostToolUse"):
            assert h["onFailure"] == "block"
    assert hp._self_call("mcp__plugin_maskguard_helper__reveal_reply")
