"""maskguard lite: the helper's file tools and the plugin built from tools/build_lite_edition.py."""
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from maskguard.helper import FILES_NAME

from .test_helper import SRC, call as hook_call, helper  # noqa: F401  (helper is a fixture)

REPO = Path(__file__).resolve().parent.parent
LITE = REPO / "lite-edition"
EMAIL, CARD = "jane.doe@example.com", "4111 1111 1111 1111"


def rpc(h, *msgs):
    env = {**os.environ, "MASKGUARD_HOME": str(h["home"]), "PYTHONPATH": str(SRC)}
    r = subprocess.run([sys.executable, "-m", "maskguard.helper", "files"], env=env, capture_output=True, timeout=90,
                       input=b"".join(json.dumps(m).encode() + b"\n" for m in msgs))
    return [json.loads(x) for x in r.stdout.splitlines()]


def tool(h, name, **args):
    [r] = rpc(h, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
    return r["result"]["content"][0]["text"], bool(r["result"].get("isError"))


@pytest.fixture
def notes(tmp_path):
    p = tmp_path / "notes.txt"
    p.write_text(f"Customer: Jane Doe\nEmail {EMAIL}, card {CARD}\n")
    return p


def test_file_is_read_masked(helper, notes):
    text, err = tool(helper, "read_masked", path=str(notes))
    assert not err and "<<EMAIL_5" in text and "<<CREDIT_CARD_5" in text and "<<PERSON_5" in text
    assert EMAIL not in text and "4111" not in text and "Jane" not in text


def test_round_trip_never_shows_a_value(helper, notes):
    ph = re.search(r"<<EMAIL_\d+>>", tool(helper, "read_masked", path=str(notes))[0]).group()
    reply = notes.with_name("reply.txt")
    reply.write_text(f"To {ph}\n")
    text, err = tool(helper, "restore_file", path=str(reply))
    assert not err and EMAIL not in text
    assert (notes.parent / "reply (restored).txt").read_text() == f"To {EMAIL}\n"
    text, err = tool(helper, "mask_file", path=str(notes))
    assert not err and EMAIL not in text and EMAIL not in (notes.parent / "notes (masked).txt").read_text()


def test_values_hidden_in_chat_or_code_cannot_be_fetched(helper, tmp_path):
    hook_call(helper, "check_prompt", session_id="chat", prompt="mail secret.person@example.org")
    hook_call(helper, "check_prompt", session_id="s1", prompt="mail other.person@example.org")
    f = tmp_path / "x.txt"
    f.write_text("<<EMAIL_1001>> <<EMAIL_1>> <<EMAIL_2>>")
    text, _ = tool(helper, "restore_file", path=str(f))
    out = (tmp_path / "x (restored).txt").read_text()
    assert out == f.read_text() and "3 unknown" in text


def test_only_the_safe_tools_are_offered(helper):
    hello, tools, bad = rpc(helper, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                            {"jsonrpc": "2.0", "method": "notifications/initialized"},
                            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                             "params": {"name": "reveal_reply", "arguments": {"delta": "<<EMAIL_1>>"}}})
    assert "read_masked" in hello["result"]["instructions"]
    assert [t["name"] for t in tools["result"]["tools"]] == ["read_masked", "mask_file", "restore_file"]
    assert bad["error"]["message"] == "unknown tool"


def test_hidden_files_and_links_to_them_are_refused(helper, tmp_path):
    (tmp_path / ".ssh").mkdir()
    for name in (".env", ".ssh/id"):
        (tmp_path / name).write_text("x=1")
    (tmp_path / "link.txt").symlink_to(tmp_path / ".env")
    for p in (".env", ".ssh/id", "link.txt", "a/../.env"):
        assert tool(helper, "read_masked", path=str(tmp_path / p))[1], p
    assert tool(helper, "read_masked", path="notes.txt")[1]
    assert tool(helper, "read_masked", path=str(Path.home() / "Library/x.txt"))[1]


def test_unreadable_files_are_refused_not_passed_on(helper, tmp_path):
    (tmp_path / "a.png").write_bytes(b"\x89PNG jane")
    (tmp_path / "b.docx").write_bytes(b"not a zip jane.doe@example.com")
    with zipfile.ZipFile(tmp_path / "c.bin", "w") as z:
        z.writestr("x", EMAIL)
    for n in ("a.png", "b.docx", "c.bin", "missing.txt"):
        text, err = tool(helper, "read_masked", path=str(tmp_path / n))
        assert err and "jane" not in text.lower()


def test_long_files_come_in_parts_without_cutting_a_placeholder(helper, tmp_path):
    f = tmp_path / "long.txt"
    f.write_text(" ".join(f"user{i}@example.com" for i in range(6000)))
    first, _ = tool(helper, "read_masked", path=str(f))
    n = int(re.search(r"Part 1 of (\d+)", first).group(1))
    assert n > 1
    bodies = [tool(helper, "read_masked", path=str(f), part=k)[0].split("\n\n", 1)[1] for k in range(1, n + 1)]
    assert "@example" not in "".join(bodies)
    for b in bodies:
        assert re.fullmatch(r"(?:\s*<<EMAIL_\d+>>\s*)+", b)
    assert tool(helper, "read_masked", path=str(f), part=n + 1)[1]


def test_plugin_holds_no_hooks_or_code_and_says_what_it_does_not_do():
    subprocess.run([sys.executable, str(REPO / "tools/build_lite_edition.py")], check=True, capture_output=True)
    files = [p for p in LITE.rglob("*") if p.is_file()]
    assert {p.suffix for p in files} <= {".md", ".json", ".png", ""} and not (LITE / "hooks").exists()
    m = json.loads((LITE / ".claude-plugin/plugin.json").read_text())
    assert "hooks" not in m and "Doesn't mask automatically" in m["description"]
    # the portal refuses these from organizations that aren't Verified, unless an address is fixed and public
    assert not {"mcpServers", "userConfig", "lspServers"} & set(m) and not (LITE / ".mcp.json").exists()
    assert FILES_NAME in (LITE / "skills/private-files/SKILL.md").read_text()
    assert "does not mask anything automatically" in (LITE / "README.md").read_text()


def test_sample_file_does_what_the_readme_says(helper):
    text, err = tool(helper, "read_masked", path=str(LITE / "examples/sample-customers.md"))
    assert not err and "8 private value(s)" in text
    assert not any(v in text for v in ("Jane", "Peter", "example.com", "example.org", "555", "4111"))
    assert "240 USD" in text and "<<PERSON_50001>>" in text
