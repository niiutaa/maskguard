"""Build maskguard as a skill: skill-edition/maskguard/ (what goes into ~/.claude/skills) and skill-edition/maskguard-skill.zip
(the same, to download or upload).

Claude Code loads a folder in ~/.claude/skills that holds .claude-plugin/plugin.json as a whole plugin
("maskguard@skills-dir"), with its hooks and commands.  So the skill is the maskguard plugin, unchanged, plus a
SKILL.md, scripts/install.py and one more SessionStart hook, which installs the Mac window the first time.
There is exactly one SKILL.md: the plugin's masked-text skill becomes part of it.

It isn't in .claude-plugin/marketplace.json: people who install the plugin never get it.

Run from the repository root after tools/build_plugin.py:  python3 tools/build_skill_edition.py
"""
from __future__ import annotations

import json
import re
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "skill-edition"
SKILL = OUT / "maskguard"
PAD_URL = re.search(r'^PAD_URL = .*"(https://[^"]+)"', (ROOT / "hooks/guard.py").read_text("utf-8"), re.M).group(1)
DESCRIPTION = (
    "Hides personal data and secrets from Claude on the user's own computer. Use when the user asks to install, set up, update or remove "
    "maskguard, when text or files contain placeholders in double angle brackets such as EMAIL_1 or PERSON_1001, or when the user asks "
    "how to hide private data, mask a file or message, or get the real values back."
)


def main() -> None:
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(ROOT / "plugin", SKILL, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))

    masked_text = (SKILL / "skills/masked-text/SKILL.md").read_text("utf-8").split("\n## ", 1)[1]
    shutil.rmtree(SKILL / "skills")
    (SKILL / "SKILL.md").write_text(f"---\nname: maskguard\ndescription: {json.dumps(DESCRIPTION)}\n---\n\n"
                                    + (ROOT / "tools/skill/SKILL.md").read_text("utf-8") + "## " + masked_text, "utf-8")
    for folder in (OUT, SKILL):
        (folder / "README.md").write_text((ROOT / "tools/README.skill.md").read_text("utf-8").replace("PAD_URL", PAD_URL), "utf-8")
    for folder in (OUT, SKILL):  # also outside, where an AI can open it by its link
        (folder / "AI-SETUP.md").write_text((ROOT / "tools/skill/AI-SETUP.md").read_text("utf-8").replace("PAD_URL", PAD_URL), "utf-8")
    shutil.copy2(ROOT / "tools/skill/install.py", SKILL / "scripts/install.py")

    shutil.copy2(SKILL / ".claude-plugin/plugin.json", SKILL / "scripts/plugin.json")  # for uploads that drop hidden folders

    hooks = json.loads((SKILL / "hooks/hooks.json").read_text("utf-8"))
    hooks["hooks"]["SessionStart"][0]["hooks"].append(
        {"type": "command", "command": 'python3 "${CLAUDE_PLUGIN_ROOT}/scripts/install.py" session', "timeout": 15})
    (SKILL / "hooks/hooks.json").write_text(json.dumps(hooks, indent=2) + "\n", "utf-8")

    files = sorted(p for p in SKILL.rglob("*") if p.is_file())
    with zipfile.ZipFile(OUT / "maskguard-skill.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            z.write(p, p.relative_to(OUT))
    print(f"built skill-edition: {len(files)} files")


if __name__ == "__main__":
    main()
