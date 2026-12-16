"""maskguard.app: the questions its window asks, and how it is built."""
import json
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_files import env, hook, menu  # noqa: E402,F401  (env is a fixture)

E = "anna.k@" + "firm-example.com"


def ask(env, op, text):  # noqa: F811
    code, out = menu(env, "window", stdin=json.dumps({"op": op, "text": text}))
    return json.loads(out), code


def test_masking_and_reading_a_reply(env):  # noqa: F811
    r, _ = ask(env, "mask", f"Write to {E} 👋\nПривет")
    assert r["ok"] and r["count"] == 1 and E not in r["text"] and "👋\nПривет" in r["text"]
    ph = r["text"].split("to ")[1].split(" ")[0]
    assert ph == "<<" + "EMAIL_1001>>"
    v, _ = ask(env, "reveal", f"Sent to {ph}, not <<" + "EMAIL_7>>")
    assert [(p["text"], p["hidden"]) for p in v["parts"]][1] == (E, True) and v["unknown"] == 1


def test_preview_stores_nothing_and_shows_what_will_be_sent(env):  # noqa: F811
    for half in ("bob@" + "firm-ex.co", "bob@" + "firm-ex.com", "bob@" + "firm-ex.company"):
        p = ask(env, "preview", f"to {half}")[0]
    assert p["count"] == 1 and "bob" not in p["text"]
    assert ask(env, "reveal", p["text"])[0]["unknown"] == 1
    assert ask(env, "mask", f"to {half}")[0]["text"] == p["text"]


def test_own_words(env):  # noqa: F811
    assert "Zorbex" in ask(env, "mask", "about Zorbex")[0]["text"]
    assert ask(env, "always", "Zorbex")[0]["ok"]
    assert "Zorbex" not in ask(env, "mask", "about Zorbex")[0]["text"]
    assert ask(env, "never", "Zorbex")[0]["ok"]
    assert "Zorbex" in ask(env, "mask", "about Zorbex")[0]["text"]


def test_a_failure_says_so_without_the_text(env, tmp_path):  # noqa: F811
    (tmp_path / "config.toml").write_text("not [ toml")
    for e, op in (({**env, "MASKGUARD_HOME": str(tmp_path)}, "mask"), (env, "something else")):
        r, code = ask(e, op, f"to {E}")
        assert code == 1 and r["ok"] is False and "text" not in r and E not in json.dumps(r)


@pytest.mark.skipif(sys.platform != "darwin" or subprocess.run(["which", "swiftc"], capture_output=True).returncode != 0,
                    reason="needs Apple's compiler")
def test_the_app_is_built_once(env, tmp_path):  # noqa: F811
    code = ("import sys; from pathlib import Path; from maskguard import menu; "
            f"print(menu.install_window_app(menu.ROOT, Path({str(tmp_path)!r})))")
    e = {**env, "MASKGUARD_APPS_DIR": str(tmp_path / "Apps")}
    app = tmp_path / "Apps/maskguard.app"
    made = []
    for _ in range(2):
        assert subprocess.run([sys.executable, "-c", code], env=e, capture_output=True, text=True).stdout.strip() == "True"
        made.append((app / "Contents/MacOS/maskguard").stat().st_mtime_ns)
    assert made[0] == made[1]  # not rebuilt: a new build would lose the user's permission to paste
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    assert info["CFBundleIdentifier"] == "dev.maskguard.window" and info["LSUIElement"]
    assert subprocess.run(["codesign", "--verify", str(app)]).returncode == 0
    assert json.loads((tmp_path / "window.json").read_text())["python"] == sys.executable
    shutil.rmtree(app)


@pytest.mark.skipif(sys.platform != "darwin", reason="a Mac app")
def test_the_window_command(env):  # noqa: F811
    def run(text):
        out = hook(env, hook_event_name="UserPromptSubmit", session_id="w", cwd="/", prompt=text)
        assert out["decision"] == "block"
        return out["reason"]
    app = Path(env["MASKGUARD_APPS_DIR"]) / "maskguard.app"
    said = run("/maskguard:window")
    assert app.exists() and ("⌃⌥M" in said or "xcode-select --install" in said)
    assert "usage" in run("/maskguard:window please")
    assert "removed" in run("/maskguard:window remove") and not app.exists()
    assert not list(Path(env["MASKGUARD_SERVICES_DIR"]).glob("*maskguard*"))
