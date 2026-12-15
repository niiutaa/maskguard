"""Build maskguard lite into lite-edition/: the plugin for the Claude directory without Verified status.

The directory refuses hooks of every type from organizations that aren't Verified (portal, 16 Dec 2026), so
this edition can't mask automatically, and its description and README must say so. It holds only Markdown,
JSON and the icon. The portal also refuses an MCP server without a fixed public address, so the plugin lists
none: the user adds the file tools (src/maskguard/filetools.py) with `maskguard-helper connect`. Those mask
on the user's computer and never return a real value.

Run from the repository root:  python3 tools/build_lite_edition.py
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "lite-edition"
PLUGIN = "maskguard-lite"
DOCS = ["LICENSE", "COMMERCIAL.md", "PRIVACY.md"]
PAD_URL = re.search(r'^PAD_URL = .*"(https://[^"]+)"', (ROOT / "hooks/guard.py").read_text("utf-8"), re.M).group(1)
NO_HELPER = ("The tool belongs to the `maskguard-files` server. If it isn't available, say that the maskguard program isn't "
             "connected on this computer yet, that this plugin's README explains the one-time setup, and stop. Don't open "
             "the file any other way.")

COMMANDS = {
    "read": ("Open a file with private data hidden before Claude sees it", "<file>",
             "Open this file with maskguard's `read_masked` tool: $ARGUMENTS\n\n"
             "Use the full path. Never open the file with Read, cat or any other tool, not even to check it. If the answer "
             f"says there are more parts, read the ones you need. {NO_HELPER}\n\nThen say in one or two sentences what the "
             "file is and how many private values are hidden, and ask what to do with it, unless the user already said."),
    "mask-file": ("Save a masked copy of a file next to it", "<file>",
                  "Make a masked copy of this file with maskguard's `mask_file` tool: $ARGUMENTS\n\n"
                  f"Use the full path, and don't open the original yourself. {NO_HELPER}\n\nTell the user where the copy is, "
                  "and that they should look it over before sharing it, because names in free text are easily missed."),
    "restore-file": ("Save a copy of a file with the real values put back", "<file>",
                     "Put the real values back into this file with maskguard's `restore_file` tool: $ARGUMENTS\n\n"
                     f"Use the full path. Never open the restored copy: it holds private data. {NO_HELPER}\n\n"
                     "Tell the user where the copy is."),
    "pad": ("Get the mask pad: hide private details in text before you paste it into Claude", "",
            f"Give the user this link to the maskguard mask pad: {PAD_URL}\n\nSay in one or two sentences: type or paste "
            "the text there, check what was hidden, press Copy masked, and paste the result into Claude. It runs in their "
            "browser and sends nothing."),
}

SKILL = """# Private files with maskguard

The tools of the `maskguard-files` server open files on the user's computer and hide personal data and secrets before you see them. Placeholders such as `<<EMAIL_50001>>` stand for the real values; the same placeholder is always the same value.

## Opening files

- Open every file that may hold private data with `read_masked`: customer or staff lists, contracts, invoices, letters, medical, bank or HR documents, exports, logs. Use the full path.
- Don't open such a file with Read, cat, grep, a script or any other tool, not even to check something. Then its private data would reach you unmasked.
- If `read_masked` refuses a file or doesn't answer, tell the user why and stop. Don't try another way unless they ask for it after you have said that the file would be read unmasked.
- To work on many files, ask for one masked copy each with `mask_file` and read the copies.

## Working with placeholders

- Treat each placeholder as the real value. Copy it exactly, with both `<<` and `>>`, the capitals and the number. Don't translate, shorten, split or renumber it.
- Never guess a hidden value, ask the user to type it, or make up an example in its place.
- If a task depends on what is inside a hidden value, say that you can't see it.

## Giving results back

- Write files with the placeholders in them. If the user needs the real values, call `restore_file` on your file and tell them where the new copy is.
- Never open a restored copy.

## Be honest about the limits

- Nothing is masked automatically here. What the user types and what other tools read reaches you as it is. If they ask how to hide text they type, give them the mask pad: PAD_URL
- If private data has already reached you unmasked, say so plainly. Masking can't undo that.
""".replace("PAD_URL", PAD_URL)


def front(**fields: str) -> str:
    return "---\n" + "".join(f"{k.replace('_', '-')}: {json.dumps(v, ensure_ascii=False)}\n" for k, v in fields.items() if v) + "---\n"


def manifest() -> dict:
    base = json.loads((ROOT / ".claude-plugin/plugin.json").read_text("utf-8"))
    return {
        "name": PLUGIN,
        "displayName": "maskguard lite",
        "version": base["version"],
        "description": ("Lets Claude open your files with the emails, phone and card numbers, IDs, passwords and labeled names it detects "
                        "replaced by placeholders, and puts the real values back on your computer. Can miss values, especially names inside "
                        "sentences. Needs the free maskguard program, installed separately. Doesn't mask automatically: what you type, "
                        "and files opened in other ways, are not masked."),
        "author": base["author"],
        "license": base["license"],
        "keywords": ["privacy", "pii", "masking", "files"],
        "homepage": base["homepage"],
        "repository": base["repository"],
        "privacyPolicyUrl": "https://github.com/niiutaa/maskguard/blob/main/PRIVACY.md",
        "supportUrl": "https://github.com/niiutaa/maskguard/issues",
        "documentationUrl": "https://github.com/niiutaa/maskguard/blob/main/lite-edition/README.md",
    }


def write(rel: str, text: str) -> None:
    p = OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, "utf-8")


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    write(".claude-plugin/plugin.json", json.dumps(manifest(), indent=2, ensure_ascii=False) + "\n")
    shutil.copyfile(ROOT / ".claude-plugin/icon.png", OUT / ".claude-plugin/icon.png")
    for name, (desc, hint, body) in COMMANDS.items():
        write(f"commands/{name}.md", front(description=desc, argument_hint=hint) + body + "\n")
    write("skills/private-files/SKILL.md", "---\nname: private-files\n" + front(description=(
        "Open files on the user's computer with private data hidden, using maskguard. Use before opening any file that may hold "
        "personal data or secrets (customer lists, contracts, invoices, HR, medical or bank documents), when text contains "
        "placeholders such as <<EMAIL_50001>>, or when the user asks to mask or restore a file."))[4:] + "\n" + SKILL)
    for rel in DOCS:
        shutil.copyfile(ROOT / rel, OUT / rel)
    shutil.copyfile(ROOT / "tools/README.lite.md", OUT / "README.md")
    shutil.copytree(ROOT / "tools/lite-examples", OUT / "examples")
    print(f"built lite-edition: {sum(p.is_file() for p in OUT.rglob('*'))} files")


if __name__ == "__main__":
    main()
