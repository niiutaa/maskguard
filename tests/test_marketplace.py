"""What people install: every plugin in the marketplace, from a folder the Claude app accepts."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PLUGINS = json.loads((REPO / ".claude-plugin/marketplace.json").read_text("utf-8"))["plugins"]


def files(folder):
    return {p.relative_to(folder).as_posix(): p for p in folder.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and p.name != ".DS_Store"}


@pytest.mark.parametrize("entry", PLUGINS, ids=lambda p: p["name"])
def test_one_plugin_per_folder(entry):
    folder = (REPO / entry["source"]).resolve()
    found = [n for n in files(folder) if n.endswith("plugin.json")]
    assert found == [".claude-plugin/plugin.json"]
    assert json.loads((folder / found[0]).read_text("utf-8"))["name"] == entry["name"]


def test_both_plugins_are_offered():
    assert [p["name"] for p in PLUGINS] == ["maskguard", "maskguard-lite"]


def test_the_uploaded_plugin_is_up_to_date():
    """plugin/ as it is now, before a rebuild: forgetting tools/build_plugin.py would ship old code."""
    for name, p in files(REPO / "plugin").items():
        assert p.read_bytes() == (REPO / name).read_bytes(), name
        assert p.stat().st_mode & 0o111 == (REPO / name).stat().st_mode & 0o111, name
    for part in ("src", "hooks", "commands", "skills", "scripts", "pad"):
        want = {n for n in files(REPO / part) if ".egg-info" not in n}
        assert set(files(REPO / "plugin" / part)) == want, part


def test_the_plugin_runs_from_its_own_folder(tmp_path):
    env = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(tmp_path), "MASKGUARD_HOME": str(tmp_path / "mg")}
    r = subprocess.run([sys.executable, str(REPO / "plugin/hooks/guard.py")], env=env, capture_output=True, text=True, timeout=60,
                       input=json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": "s", "cwd": str(tmp_path), "prompt": "/maskguard:help"}))
    assert "/maskguard:window" in json.loads(r.stdout)["reason"]
    # every file a command or the README names is there
    for md in [REPO / "plugin/README.md", *(REPO / "plugin/commands").glob("*.md")]:
        for rel in re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+\w)", md.read_text("utf-8")):
            assert (REPO / "plugin" / rel).exists(), (md.name, rel)
