"""Build the full plugin into plugin/: the folder that .claude-plugin/marketplace.json installs from.

The Claude app's plugin list skips a plugin with other plugins nested in its folder ("plugin.json must be at
.claude-plugin/plugin.json at the plugin root; found nested: ..."). The repository's main folder holds the
editions, each a plugin, so the full plugin is copied, unchanged, into a folder of its own.

Run from the repository root after every change:  python3 tools/build_plugin.py
"""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "plugin"
PARTS = [".claude-plugin/plugin.json", ".claude-plugin/icon.png", "commands", "hooks", "pad", "scripts", "skills", "src",
         "config.template.toml", "pyproject.toml", "requirements.lock", "requirements-ner.lock",
         "README.md", "LICENSE", "COMMERCIAL.md", "PRIVACY.md", "SECURITY.md"]
LEAVE = shutil.ignore_patterns("__pycache__", "*.pyc", "*.egg-info", ".DS_Store")


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    for part in PARTS:
        src, dst = ROOT / part, OUT / part
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst, ignore=LEAVE)
        else:
            shutil.copy2(src, dst)
    print(f"built plugin: {sum(p.is_file() for p in OUT.rglob('*'))} files")


if __name__ == "__main__":
    main()
