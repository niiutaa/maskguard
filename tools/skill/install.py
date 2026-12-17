#!/usr/bin/env python3
"""Puts the maskguard skill where its hooks run, and installs the Mac window (standard library only; Python 3.9+).

  install.py           set up: copy this folder to ~/.claude/skills/maskguard and install the window
  install.py remove    take both away
  install.py session   run by the skill's SessionStart hook: installs the window once, in the background

A skill uploaded to a Claude account is only text and files: Claude Code runs a skill folder's hooks and commands
when the folder is in ~/.claude/skills and holds .claude-plugin/plugin.json.  Nothing is downloaded here.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("MASKGUARD_HOME", "~/.maskguard")).expanduser()
CONFIG = Path(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude").expanduser()
DEST = CONFIG / "skills" / "maskguard"
APP = Path(os.environ.get("MASKGUARD_APPS_DIR", "~/Applications")).expanduser() / "maskguard.app"
OFFERED = HOME / "window-offered"  # the window is installed by itself only once: a user who removed it doesn't want it back


def guard():
    spec = importlib.util.spec_from_file_location("maskguard_guard", ROOT / "hooks" / "guard.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def first_offer() -> bool:
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        os.close(os.open(OFFERED, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        return True
    except FileExistsError:
        return False


def is_ours(folder: Path) -> bool:
    try:
        return json.loads((folder / ".claude-plugin/plugin.json").read_text("utf-8")).get("name") == "maskguard"
    except (OSError, ValueError, AttributeError):
        return False


def plugin_enabled() -> bool:
    """The maskguard plugin does the same work; Claude Code then leaves a skill folder of that name out."""
    try:
        on = json.loads((CONFIG / "settings.json").read_text("utf-8")).get("enabledPlugins") or {}
    except (OSError, ValueError, AttributeError):
        return False
    return any(v and k.startswith("maskguard@") and k != "maskguard@skills-dir" for k, v in on.items())


def copy_skill() -> str:
    if plugin_enabled():
        return ("The maskguard plugin is already installed and does everything this skill does, so the skill wasn't added to "
                "Claude Code as well.")
    if ROOT == DEST.resolve():
        return "The skill is in place."
    if DEST.is_symlink() or (DEST.exists() and not is_ours(DEST)):
        raise OSError(f"{DEST} exists and isn't maskguard's, so it was left alone")
    new, old = DEST.parent / ".maskguard.new", DEST.parent / ".maskguard.old"
    for d in (new, old):
        shutil.rmtree(d, ignore_errors=True)
    DEST.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ROOT, new, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
    if not is_ours(new):  # an upload may drop hidden folders
        (new / ".claude-plugin").mkdir(exist_ok=True)
        shutil.copyfile(new / "scripts/plugin.json", new / ".claude-plugin/plugin.json")
    for f in ("maskguard", "maskguard-helper"):
        (new / "scripts" / f).chmod(0o755)
    if DEST.exists():
        DEST.rename(old)
    new.rename(DEST)
    shutil.rmtree(old, ignore_errors=True)
    return f"The skill is installed in {DEST}. Start a new session in the Code tab: masking is on there from the first message."


def add_window() -> str:
    if sys.platform != "darwin":
        return "The maskguard window is for Macs only."
    first_offer()
    if APP.exists():  # a new build would lose the user's permission to check messages
        return "The maskguard window is already installed. /maskguard:window updates it."
    return guard().window_command([])


def remove() -> str:
    out = []
    if sys.platform == "darwin":
        out.append(guard().window_command(["remove"]).split(" The plugin still")[0])
    if not DEST.is_symlink() and is_ours(DEST):
        shutil.rmtree(DEST)
        out.append(f"{DEST} is deleted. Sessions that are open now may block messages: start a new one.")
    else:
        out.append("The skill wasn't installed in Claude Code.")
    out.append("If you uploaded the skill to your Claude account, remove it there too. Hidden values stay on this computer "
               "until they expire; /maskguard:forget --all deletes them, but only while maskguard is installed.")
    return "\n".join(out)


def session() -> None:
    if sys.platform != "darwin" or APP.exists() or not first_offer():
        return
    log = os.fdopen(os.open(HOME / "window-install.log", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w")
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "window"], stdin=subprocess.DEVNULL, stdout=log,
                     stderr=log, start_new_session=True, cwd=str(HOME))
    print(json.dumps({"systemMessage": "🛡️ maskguard is installing its window for Claude chat, ChatGPT and other Mac apps. "
                                       "In about a minute a shield appears in the menu bar; ⌃⌥M opens the window. "
                                       "No shield? Type /maskguard:window. Don't want it? /maskguard:window remove"},
                     ensure_ascii=False))


def main(argv: list) -> int:
    what = argv[0] if argv else "setup"
    if what == "session":
        session()
        return 0
    if what not in ("setup", "window", "remove"):
        print("usage: install.py [remove]", file=sys.stderr)
        return 2
    if sys.platform != "darwin" and not CONFIG.is_dir():
        print("This isn't the user's own computer, so nothing was installed. Ask for it in the Code tab of the Claude app.")
        return 1
    try:
        if what == "setup":
            print(copy_skill() + "\n")
        print(remove() if what == "remove" else add_window())
        return 0
    except OSError as e:
        print(f"That didn't work: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
