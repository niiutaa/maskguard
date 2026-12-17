"""In-app mode: the hooks mask through the local maskguard.inapp process."""
import json
import os
import re
import signal
import subprocess
import sys
from pathlib import Path

import pytest

GUARD = Path(__file__).resolve().parent.parent / "hooks" / "guard.py"
SYSTEM_PY39 = "/usr/bin/python3"


def run(home, payload, python=sys.executable, env_extra=None):
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_BASE_URL", "CLAUDE_CODE_ENTRYPOINT")}
    env["MASKGUARD_HOME"] = str(home)
    env["MASKGUARD_NO_UI"] = "1"  # open no browser
    env.update(env_extra or {})
    r = subprocess.run([python, str(GUARD)], input=json.dumps(payload), capture_output=True, text=True,
                       env=env, timeout=60)
    return r.returncode, (json.loads(r.stdout) if r.stdout.strip() else None), r.stderr


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "mg"
    h.mkdir()
    # never touch the real clipboard; memory-only unless a test opts in to the Keychain
    (h / "config.toml").write_text("copy_masked_prompt = false\n[vault]\nkeychain = false\n")
    yield h
    _kill_daemon(h)  # stop the local process this test started


def _kill_daemon(h):
    sys.path.insert(0, str(GUARD.parent.parent / "src"))
    from maskguard import inapp
    import socket as so
    try:
        p = inapp.socket_path(h)
        with so.socket(so.AF_UNIX, so.SOCK_STREAM) as c:
            c.settimeout(2)
            c.connect(str(p))
            c.sendall(b'{"op":"ping"}\n')
            pid = json.loads(c.recv(4096))["pid"]
        os.kill(pid, signal.SIGTERM)
    except (OSError, ValueError, KeyError):
        pass


def prompt(home, text, sid="s1", **kw):
    return run(home, {"hook_event_name": "UserPromptSubmit", "session_id": sid, "prompt": text}, **kw)


def test_clean_prompt_passes(home):
    code, out, _ = prompt(home, "refactor utils.py and add tests")
    assert code == 0 and out is None


def test_prompt_with_pii_is_stopped_and_highlighted(home):
    code, out, _ = prompt(home, "Email jane.doe@example.com that card 4111 1111 1111 1111 was charged")
    assert out["decision"] == "block"
    assert out["hookSpecificOutput"]["suppressOriginalPrompt"] is True
    r = out["reason"]
    assert "Nothing was sent" in r and "systemMessage" in out
    assert "jane.doe@example.com  →  🔒 <<EMAIL_1>>" in r
    assert "<<CREDIT_CARD_1>>" in r
    assert "Email <<EMAIL_1>> that card <<CREDIT_CARD_1>> was charged" in r  # clipboard off: shown clean to copy


def test_resent_masked_prompt_passes(home):
    prompt(home, "Email jane.doe@example.com now")
    code, out, _ = prompt(home, "Email <<EMAIL_1>> now")
    assert code == 0 and out is None


def test_same_value_same_placeholder_and_known_values(home):
    prompt(home, "Email jane.doe@example.com now")
    _, out, _ = prompt(home, "cc jane.doe@example.com and bob@example.org")
    import re
    assert re.search(r"jane\.doe@example\.com +→  🔒 <<EMAIL_1>>", out["reason"])
    assert re.search(r"bob@example\.org +→  🔒 <<EMAIL_2>>", out["reason"])


def test_tool_output_masked_and_input_restored(home):
    resp = {"type": "text", "file": {"filePath": "/x/.env", "content": "OWNER=jane.doe@example.com\nDB_PASSWORD=hunter2-Prod-9931\n"}}
    _, out, _ = run(home, {"hook_event_name": "PostToolUse", "session_id": "s1", "tool_name": "Read",
                           "tool_input": {"file_path": "/x/.env"}, "tool_response": resp})
    masked = out["hookSpecificOutput"]["updatedToolOutput"]
    assert masked["file"]["filePath"] == "/x/.env" and masked["type"] == "text"  # shape kept
    assert masked["file"]["content"] == "OWNER=<<EMAIL_1>>\nDB_PASSWORD=<<SECRET_1>>\n"

    _, out, _ = run(home, {"hook_event_name": "PreToolUse", "session_id": "s1", "tool_name": "Edit",
                           "tool_input": {"file_path": "/x/.env", "old_string": "OWNER=<<EMAIL_1>>",
                                          "new_string": "OWNER=<< email_1 >>\nPW=<<SECRET_1>>"}})
    hso = out["hookSpecificOutput"]
    assert "permissionDecision" not in hso  # never bypasses the user's permission prompt
    assert hso["updatedInput"] == {"file_path": "/x/.env", "old_string": "OWNER=jane.doe@example.com",
                                   "new_string": "OWNER=jane.doe@example.com\nPW=hunter2-Prod-9931"}


def test_tool_output_without_pii_untouched(home):
    code, out, _ = run(home, {"hook_event_name": "PostToolUse", "session_id": "s1", "tool_name": "Bash",
                              "tool_response": {"stdout": "3 files changed", "stderr": "", "interrupted": False}})
    assert code == 0 and out is None


def test_unknown_placeholder_denies_tool(home):
    _, out, _ = run(home, {"hook_event_name": "PreToolUse", "session_id": "s1", "tool_name": "Bash",
                           "tool_input": {"command": "echo <<EMAIL_9>>"}})
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "<<EMAIL_9>>" in out["hookSpecificOutput"]["permissionDecisionReason"]


def test_display_shows_real_values_only_for_own_session(home):
    prompt(home, "Email jane.doe@example.com now")
    _, out, _ = run(home, {"hook_event_name": "MessageDisplay", "session_id": "s1", "index": 0, "final": False,
                           "delta": "I wrote to <<EMAIL_1>>.\n"})
    assert out["hookSpecificOutput"]["displayContent"] == "I wrote to <u>jane.doe@example.com</u>.\n"
    code, out, _ = run(home, {"hook_event_name": "MessageDisplay", "session_id": "other", "delta": "<<EMAIL_1>>\n"})
    assert code == 0 and out is None


def test_session_end_forgets_values(home):
    prompt(home, "Email jane.doe@example.com now")
    run(home, {"hook_event_name": "SessionEnd", "session_id": "s1"})
    code, out, _ = run(home, {"hook_event_name": "MessageDisplay", "session_id": "s1", "delta": "<<EMAIL_1>>\n"})
    assert out is None


def test_session_start_adds_context(home):
    _, out, _ = run(home, {"hook_event_name": "SessionStart", "session_id": "s1", "source": "startup"})
    assert "placeholders" in out["hookSpecificOutput"]["additionalContext"]


def test_commands_in_app(home):
    _, out, _ = prompt(home, '/maskguard:add-term "Project Falcon" --type CODENAME')
    assert "Will always mask 'Project Falcon'" in out["reason"]
    _, out, _ = prompt(home, "/maskguard:preview risks of Project Falcon")
    assert "<<CODENAME_1>>" in out["reason"] and "Nothing was sent" in out["reason"]
    _, out, _ = prompt(home, "Summarise Project Falcon")
    assert out["decision"] == "block" and "Project Falcon  →  🔒 <<CODENAME_1>>" in out["reason"]
    _, out, _ = prompt(home, "/maskguard:vault")
    assert "<<CODENAME_1>>" in out["reason"] and "Project Falcon" not in out["reason"]
    _, out, _ = prompt(home, "/maskguard:vault --reveal")
    assert "<<CODENAME_1>>  =  Project Falcon" in out["reason"]
    _, out, _ = prompt(home, "/maskguard:status")
    assert "in-app mode" in out["reason"] and "CODENAME 1" in out["reason"]
    _, out, _ = prompt(home, '/maskguard:allow "Project Falcon"')
    code, out, _ = prompt(home, "Summarise Project Falcon")
    assert out is None
    _, out, _ = prompt(home, "/maskguard:pad")
    assert "claude.ai/artifact/" in out["reason"]


def test_off_mode_does_nothing(home):
    (home / "config.toml").write_text('hook_mode = "off"\ncopy_masked_prompt = false\n')
    code, out, _ = prompt(home, "Email jane.doe@example.com now")
    assert code == 0 and out is None


def test_socket_is_private(home):
    prompt(home, "hello")
    sys.path.insert(0, str(GUARD.parent.parent / "src"))
    from maskguard import inapp
    p = inapp.socket_path(home)
    assert oct(p.stat().st_mode & 0o777) == "0o600"
    assert oct(p.parent.stat().st_mode & 0o777) == "0o700"


@pytest.mark.skipif(not Path(SYSTEM_PY39).exists(), reason="no system python3")
def test_works_on_system_python(home):
    _, out, _ = prompt(home, "Email jane.doe@example.com now", python=SYSTEM_PY39)
    assert out["decision"] == "block" and "<<EMAIL_1>>" in out["reason"]


# ---------------------------------------------------------------------------
# Keychain persistence (macOS): values survive a restart of the local process
# ---------------------------------------------------------------------------
needs_keychain = pytest.mark.skipif(sys.platform != "darwin", reason="macOS Keychain only")


@pytest.fixture
def kc_home(home):
    (home / "config.toml").write_text("copy_masked_prompt = false\n[vault]\nkeychain = true\nkeep_days = 30\n")
    return home


def display(home, text, sid="s1"):
    return run(home, {"hook_event_name": "MessageDisplay", "session_id": sid, "delta": text})[1]


@needs_keychain
def test_values_survive_restart(kc_home):
    prompt(kc_home, "Email jane.doe@example.com now", sid="kc-1")
    _kill_daemon(kc_home)
    out = display(kc_home, "Wrote to <<EMAIL_1>>.\n", sid="kc-1")  # new process, restored from the Keychain
    assert out["hookSpecificOutput"]["displayContent"] == "Wrote to <u>jane.doe@example.com</u>.\n"
    _, out, _ = prompt(kc_home, "and bob@example.org", sid="kc-1")
    assert "<<EMAIL_2>>" in out["reason"]  # numbering continues after the restore
    _, out, _ = prompt(kc_home, "/maskguard:status", sid="kc-1")
    assert "Keychain" in out["reason"] and "EMAIL 2" in out["reason"]
    assert "jane.doe" not in (kc_home / "sessions.json").read_text()  # the index holds no values


@needs_keychain
def test_large_values_are_split_and_restored(kc_home):
    key = "-----BEGIN RSA PRIVATE KEY-----\n" + "\n".join("A" * 64 for _ in range(120)) + "\n-----END RSA PRIVATE KEY-----"
    _, out, _ = run(kc_home, {"hook_event_name": "PostToolUse", "session_id": "kc-2", "tool_name": "Read",
                              "tool_response": {"content": key}})
    assert out["hookSpecificOutput"]["updatedToolOutput"]["content"] == "<<PRIVATE_KEY_1>>"
    assert json.loads((kc_home / "sessions.json").read_text())["kc-2"]["chunks"] > 1
    _kill_daemon(kc_home)
    _, out, _ = run(kc_home, {"hook_event_name": "PreToolUse", "session_id": "kc-2", "tool_name": "Write",
                              "tool_input": {"file_path": "/x/k.pem", "content": "<<PRIVATE_KEY_1>>"}})
    assert out["hookSpecificOutput"]["updatedInput"]["content"] == key


@needs_keychain
def test_forget_deletes_stored_values(kc_home):
    prompt(kc_home, "Email jane.doe@example.com now", sid="kc-3")
    _, out, _ = prompt(kc_home, "/maskguard:forget", sid="kc-3")
    assert "Deleted" in out["reason"]
    _kill_daemon(kc_home)
    assert display(kc_home, "<<EMAIL_1>>\n", sid="kc-3") is None
    assert "kc-3" not in json.loads((kc_home / "sessions.json").read_text())


@needs_keychain
def test_keep_days_zero_deletes_at_session_end(kc_home):
    (kc_home / "config.toml").write_text("copy_masked_prompt = false\n[vault]\nkeychain = true\nkeep_days = 0\n")
    prompt(kc_home, "Email jane.doe@example.com now", sid="kc-4")
    run(kc_home, {"hook_event_name": "SessionEnd", "session_id": "kc-4"})
    _kill_daemon(kc_home)
    assert display(kc_home, "<<EMAIL_1>>\n", sid="kc-4") is None


@needs_keychain
def test_old_sessions_are_purged_on_start(kc_home):
    prompt(kc_home, "Email jane.doe@example.com now", sid="kc-5")
    _kill_daemon(kc_home)
    idx = json.loads((kc_home / "sessions.json").read_text())
    idx["kc-5"]["saved"] -= 31 * 86400  # pretend it was last used 31 days ago
    (kc_home / "sessions.json").write_text(json.dumps(idx))
    assert display(kc_home, "<<EMAIL_1>>\n", sid="kc-5") is None
    assert "kc-5" not in json.loads((kc_home / "sessions.json").read_text())


def test_memory_only_mode_forgets_on_restart(home):
    prompt(home, "Email jane.doe@example.com now", sid="mem")
    _kill_daemon(home)
    assert display(home, "<<EMAIL_1>>\n", sid="mem") is None
    assert not (home / "sessions.json").exists()


def test_reveal_underlines_every_value_across_batches(home):
    mail = "maks" + "@corp.example"
    prompt(home, f"I am Maksim, mail {mail}")
    md = lambda delta, final=False: run(home, {"hook_event_name": "MessageDisplay", "session_id": "s1", "message_id": "m1",
                                               "final": final, "delta": delta})[1]["hookSpecificOutput"]["displayContent"]
    N, E = "<" + "<PERSON_1>" + ">", "<" + "<EMAIL_1>" + ">"
    u = f"<u>{mail}</u>"
    assert md(f"Hi {N}, see [mail](mailto:{E}), the address ({E}), E:{E} and `to={E}`.\n```python\nTO = '{E}'\n") == (
        f"Hi <u>Maksim</u>, see <u>[mail](mailto:{mail})</u>, the address ({u}), E:{u} and `to=`<u>`{mail}`</u>.\n"
        f"```python\nTO = '{mail}'\n")
    # still inside the fence opened in the previous batch: plain, then listed under the block
    assert md(f"NAME = '{N}'\n```\n") == (
        f"NAME = 'Maksim'\n```\n\n🔒 Hidden from Claude in this code: {u}, <u>Maksim</u>\n\n")
    assert md(f"Thanks, {N}!\n", final=True) == "Thanks, <u>Maksim</u>!\n"


def test_reveal_underlines_unusual_values_and_places():
    from maskguard.inapp import reveal
    from maskguard.vault import Vault
    v = Vault()
    ph = v.placeholder_for if hasattr(v, "placeholder_for") else v.mask
    show = lambda text: reveal(v, text, None, "underline")[0]
    odd, key = ph("p*ss<w>&_rd", "SECRET"), ph("line one\nline two", "PRIVATE_KEY")
    assert show(f"pw={odd}") == "pw=<u>p\\*ss\\<w\\>\\&\\_rd</u>"  # shown literally, not as markup
    assert show(f"key: {key}") == "key: <u>line one</u>\n<u>line two</u>"
    tok = ph("abc123def456", "SECRET")  # in a web address the whole link is underlined, so that it keeps working
    assert show(f"Open https://x.example/?t={tok}&x=1, then {tok}") == (
        "Open <u>https://x.example/?t=abc123def456&x=1,</u> then <u>abc123def456</u>")
    assert show(f"[open](https://x.example/{tok}) or [docs](https://x.example)") == (
        "<u>[open](https://x.example/abc123def456)</u> or [docs](https://x.example)")
    block = f"1. Run:\n    ```bash\n    a {odd}\n    ```\n    Done\n"  # a code block inside a list
    out = show(block)
    assert "    a p*ss<w>&_rd\n" in out and "\n    🔒 Hidden from Claude in this code: <u>" in out and out.endswith("    Done\n")
    assert show("```\nno hidden values\n```\n") == "```\nno hidden values\n```\n"


def test_reveal_plain_style(home):
    (home / "config.toml").write_text('copy_masked_prompt = false\nreveal_style = "plain"\n[vault]\nkeychain = false\n')
    prompt(home, "mail jane.doe@example.com")
    out = display(home, "to <<EMAIL_1>>\n")
    assert out["hookSpecificOutput"]["displayContent"] == "to jane.doe@example.com\n"


def test_stopped_message_marks_placeholders_when_copied(monkeypatch):
    sys.path.insert(0, str(GUARD.parent))
    import guard
    items = [{"value": "jane.doe@example.com", "placeholder": "<<EMAIL_1>>", "type": "EMAIL"}]
    msg = guard.blocked_prompt_message("mail <<EMAIL_1>> now", items, copied=True)
    assert "mail 🔒<<EMAIL_1>> now" in msg and "jane.doe@example.com  →  🔒 <<EMAIL_1>>" in msg
    assert "mail <<EMAIL_1>> now" in guard.blocked_prompt_message("mail <<EMAIL_1>> now", items, copied=False)


def test_reveal_bold_style(home):
    (home / "config.toml").write_text('copy_masked_prompt = false\nreveal_style = "bold"\n[vault]\nkeychain = false\n')
    prompt(home, "mail jane.doe@example.com")
    assert display(home, "to <<EMAIL_1>>\n")["hookSpecificOutput"]["displayContent"] == "to **jane.doe@example.com**\n"


def test_the_apps_paste_tags_stay_out_of_the_masked_prompt(home):
    pasted = '\n\n<pasted_content id="7ef2">\nTo: pat@example.com\n\nHi there\n</pasted_content id="7ef2">\n'
    _, out, _ = prompt(home, "Shorten this:" + pasted + "\nThanks")
    assert "pasted_content" not in out["reason"] and "pat@example.com  →" in out["reason"]
    want = "Shorten this:\nTo: @\n\nHi there\n\nThanks".replace("@", "<" + "<EMAIL_1>" + ">")
    assert "    " + want.replace("\n", "\n    ") + "\n" in out["reason"]
    # only the app's own lines go: text about the tag stays
    _, out, _ = prompt(home, 'Why is there <pasted_content id="7ef2"> near pat@example.com?')
    assert 'there <pasted_content id="7ef2"> near' in out["reason"]


def test_pasted_command_arguments_work(home):
    paste = '\n\n<pasted_content id="7ef2">\nFalconware\n</pasted_content id="7ef2">\n'
    prompt(home, "/maskguard:add-term" + paste)
    assert "pasted_content" not in (home / "dictionary.toml").read_text()
    _, out, _ = prompt(home, "Tell me about Falconware")
    assert out["decision"] == "block" and "Falconware  →" in out["reason"]


def test_pictures_are_left_intact_but_text_beside_them_is_masked(home):
    import base64
    import random
    heads = {"png": b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR", "jpeg": b"\xff\xd8\xff\xe0", "gif": b"GIF89a", "webp": b"RIFF\0\0\0\0WEBP"}
    for i, (kind, head) in enumerate(heads.items()):
        pic = base64.b64encode(head + random.Random(i).randbytes(60000)).decode()
        for resp in ([{"type": "image", "data": pic, "mimeType": f"image/{kind}"}],
                     [{"type": "image", "source": {"type": "base64", "media_type": f"image/{kind}", "data": pic}}],
                     {"type": "image", "file": {"base64": pic, "type": f"image/{kind}"}}):
            _, out, _ = run(home, {"hook_event_name": "PostToolUse", "session_id": "s1", "tool_name": "x", "tool_input": {},
                                   "tool_response": [resp, {"type": "text", "text": "mail pat@example.com"}]})
            new = json.dumps(out["hookSpecificOutput"]["updatedToolOutput"])
            assert pic in new and "pat@" not in new
            _, out, _ = run(home, {"hook_event_name": "PostToolUse", "session_id": "s1", "tool_name": "x", "tool_input": {},
                                   "tool_response": resp})
            assert out is None


def test_text_posing_as_a_picture_is_masked(home):
    for v in ("iVBORw0KGgo pat@example.com", "/9j/ pat@example.com", "pat@example.com"):
        _, out, _ = run(home, {"hook_event_name": "PostToolUse", "session_id": "s1", "tool_name": "x", "tool_input": {},
                               "tool_response": {"type": "image", "data": v}})
        assert "pat@" not in json.dumps(out)


NOTE = "<system-reminder>\nThe user started this session without a folder.\n\nWork in the scratch one.\n</system-reminder>\n"


def ready(out):
    return out["reason"].split("Enter):\n\n", 1)[1].split("\n\nHidden from Claude", 1)[0]


def test_the_apps_note_stays_out_of_the_masked_prompt(home):
    ph1 = "<" + "<EMAIL_1>" + ">"
    paste = '\n\n<pasted_content id="7ef2">\n%s</pasted_content id="7ef2">\n'
    for text in (NOTE + "\n\nTo: pat@example.com", NOTE + NOTE + "\nTo: pat@example.com",
                 paste % (NOTE + "\n\nTo: pat@example.com\n"), paste % NOTE + "\nTo: pat@example.com"):
        _, out, _ = prompt(home, text)
        assert ready(out) == "    To: " + ph1, text
    # a private value only in the app's note: the user gets their own text back, and is told why
    _, out, _ = prompt(home, NOTE.replace("a folder", "a folder. Report: pat" + "@corp.example") + "\nUnderline all values, please")
    assert ready(out) == "    Underline all values, please\n\nThe Claude app adds a note of its own to this message, and " \
        "1 hidden value was only there, not in your text.\nThe note was left out, so what is ready to send is exactly what you wrote. /maskguard:vault --reveal shows the value."
    # not at the start: the user's own text
    _, out, _ = prompt(home, "To: pat@example.com\n" + NOTE + "end")
    assert "started this session" in ready(out)


def test_a_private_value_in_the_apps_note_is_never_sent(home):
    _, out, _ = prompt(home, NOTE.replace("a folder", "a folder of pat@example.com") + "\nHello")
    assert out["decision"] == "block" and ready(out).startswith("    Hello\n\nThe Claude app adds a note")


def test_command_after_the_apps_note_runs_locally(home):
    _, out, _ = prompt(home, NOTE + "\n\n/maskguard:help")
    assert out["decision"] == "block" and "/maskguard:pad" in out["reason"]


@pytest.mark.parametrize("works", [True, False])
def test_pad_command_opens_the_pad(home, tmp_path, works):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name in ("open", "xdg-open"):
        (bin_ / name).write_text(f'#!/bin/sh\necho "$@" >> "{tmp_path}/opened"\nexit {0 if works else 1}\n')
        (bin_ / name).chmod(0o755)
    _, out, _ = run(home, {"hook_event_name": "UserPromptSubmit", "session_id": "s1", "prompt": "/maskguard:pad pat@example.com"},
                    env_extra={"PATH": f"{bin_}:{os.environ['PATH']}", "MASKGUARD_NO_UI": ""})
    opened = (tmp_path / "opened").read_text().split()
    assert len(opened) == 1 and opened[0].startswith("https://claude.ai/artifact/")  # the plain address, nothing the user typed
    assert out["decision"] == "block" and opened[0] in out["reason"]
    assert ("is open in your browser" in out["reason"]) == works


def test_the_apps_session_names_are_not_secrets(home):
    """They once were, after "session_id:", and then the app's own note blocked every message of the user."""
    name = "local_" + "1b2c3d4e-0674-4dc8-b7df-42070402028e"
    text = f"Started session (session_id: {name}, name: y). Token: abc123def456"
    _, out, _ = run(home, {"hook_event_name": "PostToolUse", "session_id": "s1", "tool_name": "X", "tool_response": text})
    seen = out["hookSpecificOutput"]["updatedToolOutput"]
    assert name in seen and "abc123def456" not in seen
    note = f"<system-reminder>\nLinked sessions now: y = {name} (working).\n</system-reminder>\n"
    assert prompt(home, note + "\nwhat else is possible?")[1] is None
    assert prompt(home, f"session token={name[6:]}")[1]["decision"] == "block"  # other session numbers stay hidden


# ---------------------------------------------------------------------------
# text that one session passes to another, and the app's notes about other sessions
PH9 = re.compile("<" + r"<EMAIL_9\d{8}>>")


def pre(home, tool, tool_input, sid="s1"):
    _, out, _ = run(home, {"hook_event_name": "PreToolUse", "session_id": sid, "tool_name": tool, "tool_input": tool_input})
    return out and out["hookSpecificOutput"]


def test_text_for_another_session_carries_no_private_value_and_is_not_blocked(home):
    mail, ph1 = "pat" + "@corp.example", "<" + "<EMAIL_1>>"
    prompt(home, f"To: {mail}", sid="a")
    for tool, key in (("mcp__ccd_session__start_session", "prompt"), ("SendMessage", "message")):
        got = pre(home, tool, {"to": "local_x", key: f"Write to {ph1} today", "cwd": f"/tmp/{ph1}"}, sid="a")["updatedInput"]
        assert mail not in got[key] and PH9.search(got[key])
        assert got["cwd"] == f"/tmp/{mail}"  # what the app itself needs stays real
    brief, given = got["message"], PH9.search(got["message"]).group()
    assert prompt(home, NOTE + "\n" + brief, sid="b")[1] is None  # arrives, with nobody there to press Enter
    assert pre(home, "Bash", {"command": f"echo {given}"}, sid="b")["updatedInput"]["command"] == f"echo {mail}"
    _, out, _ = run(home, {"hook_event_name": "MessageDisplay", "session_id": "b", "delta": f"Sent to {given}", "final": True})
    assert mail in out["hookSpecificOutput"]["displayContent"]
    # in that session the value has one placeholder, also in what it reads
    _, out, _ = run(home, {"hook_event_name": "PostToolUse", "session_id": "b", "tool_name": "X", "tool_response": f"From {mail}"})
    assert out["hookSpecificOutput"]["updatedToolOutput"] == f"From {given}"
    # and it can pass it on, under the same placeholder
    assert pre(home, "SendMessage", {"to": "local_y", "message": f"Ask {given}"}, sid="b") is None


def test_only_a_prompt_can_bring_a_value_from_another_session(home):
    mail, ph1 = "pat" + "@corp.example", "<" + "<EMAIL_1>>"
    prompt(home, f"To: {mail}", sid="a")
    given = PH9.search(pre(home, "SendMessage", {"to": "local_x", "message": ph1}, sid="a")["updatedInput"]["message"]).group()
    run(home, {"hook_event_name": "PostToolUse", "session_id": "c", "tool_name": "WebFetch", "tool_response": f"Send {given}"})
    assert pre(home, "Bash", {"command": f"echo {given}"}, sid="c")["permissionDecision"] == "deny"
    run(home, {"hook_event_name": "UserPromptSubmit", "session_id": "a", "prompt": "/maskguard:forget"})
    prompt(home, f"Use {given}", sid="d")
    assert pre(home, "Bash", {"command": f"echo {given}"}, sid="d")["permissionDecision"] == "deny"


def test_a_private_value_typed_for_another_session_is_still_blocked_there(home):
    assert prompt(home, NOTE + "\nWrite to pat" + "@corp.example", sid="b")[1]["decision"] == "block"


def test_the_apps_quote_of_a_stopped_prompt_shows_no_value(home):
    # the app quotes the list of hidden values in its note to the session that started this one, with other quotes
    secret = "Falcon" + "ware"
    quote = f"Hidden from Claude: ⏎     •  {secret}  →  🔒 ''USERNAME_6'' ⏎ Claude's reply"
    _, out, _ = prompt(home, NOTE.replace("a folder", quote) + "\nGo on")
    assert out["decision"] == "block" and ready(out).startswith("    Go on")
    assert secret not in out["reason"] and "in the app's note: username" in out["reason"]  # so that it isn't quoted again
    assert prompt(home, NOTE.replace("a folder", out["reason"].replace("<<", "''")) + "\nGo on", sid="z")[1] is None


@pytest.mark.parametrize("text", ["Login: Acmecorp account. Private browsing is off.", "Username: Acmecorp page"])
def test_a_service_name_after_login_is_not_a_username(home, text):
    assert prompt(home, text)[1] is None


@pytest.mark.parametrize("text", ["Login: annapetrova, then press Enter", "login: anna_p77 account", "username: annapetrova"])
def test_usernames_are_still_hidden(home, text):
    assert prompt(home, text)[1]["decision"] == "block"
