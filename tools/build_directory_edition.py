"""Build the directory edition of maskguard into directory-edition/.

The Claude plugin directory accepts only the plugin's own files from a submitted
folder, starts hooks through a plain shell script named by a full
${CLAUDE_PLUGIN_ROOT} path, and holds or refuses tests, installers, package
lists, TOML and anything that downloads code. This edition keeps exactly what
the Code tab needs (the hooks, the in-app masking process, the detectors, the
in-app commands and the mask pad) and leaves out the terminal proxy, its
installer, the tests and the developer files.

Run from the repository root:  python3 tools/build_directory_edition.py
Submit the folder "directory-edition" on branch main in the developer portal.
"""
from __future__ import annotations

import json
import shutil
import stat
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "directory-edition"

# the in-app runtime: what hooks/guard.py and `python -m maskguard.inapp` import
RUNTIME = ["__init__.py", "_toml.py", "config.py", "vault.py", "placeholder.py", "figures.py", "inapp.py", "filemask.py",
           "keychain_store.py", "detectors/__init__.py", "detectors/base.py", "detectors/patterns.py", "detectors/more.py", "detectors/tables.py",
           "detectors/ner.py"]
COMMANDS = ["status", "preview", "vault", "add-term", "allow", "forget", "mask-file", "restore-file", "pad", "business", "help"]
DOCS = ["LICENSE", "COMMERCIAL.md"]
GUARD_SH = '#!/bin/sh\nexec python3 "${CLAUDE_PLUGIN_ROOT}/hooks/guard.py"\n'


def copy(rel_src: str, rel_dst: str | None = None) -> None:
    dst = OUT / (rel_dst or rel_src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / rel_src, dst)


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()

    manifest = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
    for key in ("network",):  # fields the directory doesn't accept
        manifest.pop(key, None)
    (OUT / ".claude-plugin").mkdir()
    (OUT / ".claude-plugin/plugin.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    copy(".claude-plugin/icon.png")

    hooks = json.loads((ROOT / "hooks/hooks.json").read_text())
    for groups in hooks["hooks"].values():
        for group in groups:
            for h in group["hooks"]:
                h["command"] = '"${CLAUDE_PLUGIN_ROOT}/hooks/guard.sh"'
    (OUT / "hooks").mkdir()
    (OUT / "hooks/hooks.json").write_text(json.dumps(hooks, indent=2) + "\n")
    sh = OUT / "hooks/guard.sh"
    sh.write_text(GUARD_SH)
    sh.chmod(sh.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    copy("hooks/guard.py")

    for rel in RUNTIME:
        copy(f"src/maskguard/{rel}")
    for name in COMMANDS:
        copy(f"commands/{name}.md")
    copy("skills/masked-text/SKILL.md")
    copy("pad/maskpad.html")
    for rel in DOCS:
        copy(rel)
    copy("tools/README.directory.md", "README.md")

    files = sorted(p.relative_to(OUT).as_posix() for p in OUT.rglob("*") if p.is_file())
    size = sum((OUT / f).stat().st_size for f in files if not f.endswith(".png"))
    print(f"built {OUT.relative_to(ROOT)}: {len(files)} files, {size / 1024:.0f} KiB without images")
    for f in files:
        print("  " + f)


if __name__ == "__main__":
    main()
