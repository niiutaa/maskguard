"""The directory edition: built from this repository, run exactly as the app runs it
(hooks.json command through hooks/guard.sh, with CLAUDE_PLUGIN_ROOT set)."""
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
ED = REPO / "directory-edition"
ALLOWED_SUFFIXES = {".md", ".json", ".png", ".py", ".sh", ".html", ""}  # "" = LICENSE


@pytest.fixture(scope="module", autouse=True)
def built():
    subprocess.run([sys.executable, str(REPO / "tools" / "build_directory_edition.py")], check=True,
                   capture_output=True)


def hook_command():
    hooks = json.loads((ED / "hooks/hooks.json").read_text())["hooks"]
    commands = {h["command"] for groups in hooks.values() for g in groups for h in g["hooks"]}
    assert commands == {'"${CLAUDE_PLUGIN_ROOT}/hooks/guard.sh"'}
    return commands.pop()


def run(home, payload):
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_BASE_URL", "CLAUDE_CODE_ENTRYPOINT")}
    env.update(MASKGUARD_HOME=str(home), CLAUDE_PLUGIN_ROOT=str(ED))
    cmd = hook_command().replace("${CLAUDE_PLUGIN_ROOT}", str(ED))
    r = subprocess.run(["/bin/sh", "-c", cmd], input=json.dumps(payload), capture_output=True, text=True,
                       env=env, timeout=60)
    return r.returncode, (json.loads(r.stdout) if r.stdout.strip() else None)


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "mg"
    h.mkdir()
    (h / "config.toml").write_text("copy_masked_prompt = false\n[vault]\nkeychain = false\n")
    yield h
    sys.path.insert(0, str(ED / "src"))
    from maskguard import inapp
    import signal
    import socket as so
    try:
        with so.socket(so.AF_UNIX, so.SOCK_STREAM) as c:
            c.settimeout(2)
            c.connect(str(inapp.socket_path(h)))
            c.sendall(b'{"op":"ping"}\n')
            os.kill(json.loads(c.recv(4096))["pid"], signal.SIGTERM)
    except (OSError, ValueError, KeyError):
        pass


def test_only_plugin_files_are_shipped():
    files = [p.relative_to(ED).as_posix() for p in ED.rglob("*") if p.is_file()]
    assert not [f for f in files if f.startswith(("tests/", "scripts/")) or "__pycache__" in f]
    assert not [f for f in files if Path(f).suffix not in ALLOWED_SUFFIXES]
    for banned in ("proxy.py", "cli.py", "server.py", "stream.py", "review.py", "control.py",
                   "requirements.lock", "pyproject.toml", "config.template.toml", "commands/setup.md"):
        assert not any(f.endswith(banned) for f in files), banned
    size = sum((ED / f).stat().st_size for f in files if not f.endswith(".png"))
    assert size < 500 * 1024
    assert "network" not in json.loads((ED / ".claude-plugin/plugin.json").read_text())
    assert (ED / "hooks/guard.sh").stat().st_mode & 0o111
    text = "\n".join((ED / f).read_text() for f in files if not f.endswith(".png"))
    assert "pip install" not in text


def test_masks_and_restores_through_the_shell_script(home):
    code, out = run(home, {"hook_event_name": "UserPromptSubmit", "session_id": "e1",
                           "prompt": "I am Maksim, mail jane.doe@example.com"})
    assert code == 0 and out["decision"] == "block"
    assert "Maksim  →  🔒 <<PERSON_1>>" in out["reason"] and "→  🔒 <<EMAIL_1>>" in out["reason"]
    code, out = run(home, {"hook_event_name": "MessageDisplay", "session_id": "e1", "delta": "Hi <<PERSON_1>>\n"})
    assert out["hookSpecificOutput"]["displayContent"] == "Hi <u>Maksim</u>\n"
    code, out = run(home, {"hook_event_name": "PreToolUse", "session_id": "e1", "tool_name": "Write",
                           "tool_input": {"file_path": "/x/a.txt", "content": "to <<EMAIL_1>>"}})
    assert out["hookSpecificOutput"]["updatedInput"]["content"] == "to jane.doe@example.com"


def test_proxy_commands_explain_they_are_not_included(home):
    code, out = run(home, {"hook_event_name": "UserPromptSubmit", "session_id": "e2", "prompt": "/maskguard:start"})
    assert out["decision"] == "block" and "doesn't include" in out["reason"]
    code, out = run(home, {"hook_event_name": "UserPromptSubmit", "session_id": "e2", "prompt": "/maskguard:help"})
    assert "/maskguard:forget" in out["reason"]


def test_front_matter_is_plain_quoted_lines():
    """The directory refuses front matter that could be read two ways."""
    import re
    root = Path(__file__).resolve().parent.parent
    files = [f for d in (".", "directory-edition", "connector-edition", "lite-edition") for p in ("commands/*.md", "skills/*/SKILL.md")
             for f in (root / d).glob(p)]
    assert len(files) > 30
    for f in files:
        for line in f.read_text("utf-8").split("---\n")[1].splitlines():
            assert re.fullmatch(r'[a-z-]+: (?:[a-z-]+|"(?:[^"\\]|\\.)*")', line), (f, line)
