"""End-to-end check of the skill edition with the real Claude Code CLI, entirely on this computer.

Like e2e_lite.py: a fake Anthropic API on 127.0.0.1 plays the model and records all it receives.  Config folder,
maskguard folder, Applications and Services are throwaway ones.

    .venv/bin/python tests/e2e_skill.py [path/to/claude]
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

from e2e_connector import CARD, EMAIL, REPO, FakeAPI, free_port
from e2e_lite import Model

PH = "<<" + "EMAIL_1>>"


def main() -> int:
    claude = sys.argv[1] if len(sys.argv) > 1 else shutil.which("claude") or str(Path("~/.local/bin/claude").expanduser())
    tmp = Path(tempfile.mkdtemp(prefix="mg-e2e-")).resolve()
    subprocess.run([sys.executable, str(REPO / "tools/build_skill_edition.py")], check=True, capture_output=True)
    zipped = REPO / "skill-edition/maskguard-skill.zip"
    aport = free_port()
    api = ThreadingHTTPServer(("127.0.0.1", aport), Model)
    threading.Thread(target=api.serve_forever, daemon=True).start()
    base = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "CLAUDE", "MASKGUARD_"))}
    base.update(ANTHROPIC_BASE_URL=f"http://127.0.0.1:{aport}", ANTHROPIC_API_KEY="sk-" + "dummy", DISABLE_TELEMETRY="1",
                CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1", MASKGUARD_NO_UI="1")
    homes, ok = [], True

    def check(name, cond):
        nonlocal ok
        ok &= bool(cond)
        print(("PASS " if cond else "FAIL ") + name, flush=True)

    def machine(name):
        d = tmp / name
        for sub in ("mg", "work", "cfg/skills"):
            (d / sub).mkdir(parents=True)
        homes.append(d / "mg")
        (d / "mg/config.toml").write_text("copy_masked_prompt = false\n[vault]\nkeychain = false\n")
        (d / "work/notes.txt").write_text(f"Customer email {EMAIL}, card {CARD}\n")
        return d, {**base, "CLAUDE_CONFIG_DIR": str(d / "cfg"), "MASKGUARD_HOME": str(d / "mg"),
                   "MASKGUARD_APPS_DIR": str(d / "Apps"), "MASKGUARD_SERVICES_DIR": str(d / "Services")}

    def run(d, env, prompt, steps=()):
        Model.steps, start = list(steps), len(FakeAPI.log)
        r = subprocess.run([claude, "-p", "--model", "claude-sonnet-5-5", "--output-format", "stream-json", "--verbose",
                            "--allowedTools", "Read,Write", "--", prompt], cwd=d / "work", env=env, capture_output=True,
                           text=True, timeout=300)
        return r.stdout + r.stderr, "\n".join(x["body"] for x in FakeAPI.log[start:])

    def masking_works(where, d, env):
        out, seen = run(d, env, "Read the notes.", [
            ("Read", {"file_path": str(d / "work/notes.txt")}),
            ("Write", {"file_path": str(d / "work/out.txt"), "content": f"contact: {PH}\n"})])
        (d / "read.log").write_text(out)
        check(f"{where}: the model saw placeholders, no real value", PH in seen and EMAIL not in seen and CARD not in seen)
        made = d / "work/out.txt"
        check(f"{where}: the written file has the real email", made.exists() and EMAIL in made.read_text())
        out, seen = run(d, env, f"Write to {EMAIL}")
        (d / "prompt.log").write_text(out)
        check(f"{where}: a prompt with private data isn't sent", EMAIL not in seen and "Write to" not in seen)

    def installer(env, folder, *args):
        return subprocess.run([sys.executable, str(folder / "scripts/install.py"), *args], env=env, capture_output=True,
                              text=True, timeout=200)

    try:
        # 1. unzipped into the skills folder
        d, env = machine("unzipped")
        subprocess.run(["unzip", "-q", str(zipped), "-d", str(d / "cfg/skills")], check=True)
        masking_works("unzipped", d, env)
        out, seen = run(d, env, "/maskguard:help")
        check("the commands run locally", "/maskguard:window" in out and "/maskguard:window" not in seen)
        app = d / "Apps/maskguard.app"
        for _ in range(180):
            if app.exists():
                break
            time.sleep(1)
        check("the window installed itself", (app / "Contents/MacOS/maskguard").exists()
              and subprocess.run(["codesign", "--verify", str(app)]).returncode == 0)
        time.sleep(2)
        run(d, env, "/maskguard:window remove")
        check("/maskguard:window remove takes it away", not app.exists())
        run(d, env, "hello")
        time.sleep(45)
        check("a removed window stays away", not app.exists())

        # 2. uploaded to the account: only a copy elsewhere, perhaps without hidden folders; the user asks to set it up
        d, env = machine("uploaded")
        up = d / "synced/maskguard"
        subprocess.run(["unzip", "-q", str(zipped), "-d", str(up.parent)], check=True)
        shutil.rmtree(up / ".claude-plugin")
        (up / "scripts/maskguard").chmod(0o644)
        r = installer(env, up)
        (d / "install.log").write_text(r.stdout + r.stderr)
        check("uploaded: setup installs the skill and the window", r.returncode == 0 and (d / "Apps/maskguard.app").exists()
              and os.access(d / "cfg/skills/maskguard/scripts/maskguard", os.X_OK))
        masking_works("uploaded", d, env)
        r = installer(env, up)
        check("uploaded: setup can be repeated", r.returncode == 0 and "already installed" in r.stdout)
        r = installer(env, d / "cfg/skills/maskguard", "remove")
        check("uploaded: remove takes everything away", r.returncode == 0 and not (d / "cfg/skills/maskguard").exists()
              and not (d / "Apps/maskguard.app").exists())

        # 3. somebody who has the plugin, or another skill of that name
        d, env = machine("has-plugin")
        window = d / "Apps/maskguard.app/Contents/MacOS/maskguard"  # one they already allowed to check messages
        window.parent.mkdir(parents=True)
        window.write_text("theirs")
        (d / "cfg/settings.json").write_text(json.dumps({"enabledPlugins": {"maskguard@maskguard": True}}))
        r = installer(env, up)
        check("with the plugin: no second copy, and the window isn't rebuilt", "already installed" in r.stdout
              and not (d / "cfg/skills/maskguard").exists() and window.read_text() == "theirs")
        (d / "cfg/settings.json").unlink()
        (d / "cfg/skills/maskguard").mkdir()
        (d / "cfg/skills/maskguard/SKILL.md").write_text("theirs")
        r = installer(env, up)
        check("another skill of that name is left alone", r.returncode == 1 and (d / "cfg/skills/maskguard/SKILL.md").read_text() == "theirs")

        # 4. ChatGPT or another AI: only the window, no Claude Code
        d, env = machine("window-only")
        shutil.rmtree(d / "cfg")
        check("window only: status says what is missing", installer(env, up, "status").stdout.count("NOT  ") == 2)
        (d / "Apps/maskguard.app/Contents/MacOS").mkdir(parents=True)  # the simpler app, made without Apple's tools
        check("window only: status names the simpler app", "xcode-select --install" in installer(env, up, "status").stdout)
        r = installer(env, up, "window")
        check("window only: the simpler app is replaced, Claude's folder isn't made", r.returncode == 0
              and (d / "Apps/maskguard.app/Contents/MacOS/maskguard").exists() and not (d / "cfg").exists())
        said = installer(env, up, "status").stdout
        check("window only: status sees it, and that it isn't running", "OK   the window is installed" in said and "NOT  running" in said)
    finally:
        api.shutdown()
        sys.path.insert(0, str(REPO / "src"))
        from maskguard import inapp
        for home in homes:
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
                    c.settimeout(2)
                    os.environ["MASKGUARD_HOME"] = str(home)
                    c.connect(str(inapp.socket_path(home)))
                    c.sendall(b'{"op":"ping"}\n')
                    os.kill(json.loads(c.recv(4096))["pid"], signal.SIGTERM)
            except (OSError, ValueError, KeyError):
                pass
    print(f"\nlogs: {tmp}")
    print("ALL PASSED" if ok else "SOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
