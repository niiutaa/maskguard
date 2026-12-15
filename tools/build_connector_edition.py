"""Build the connector edition of maskguard into connector-edition/.

The connector edition is for the Claude plugin directory when the publisher is not a Verified organization.
It ships no code at all: only JSON, Markdown and the icon. Its hooks are `mcp_tool` hooks that call the
tools of the plugin's MCP server, and that server's address and key are plugin options (userConfig) that
the user fills in with the maskguard helper running on their own computer (src/maskguard/helper.py,
installed separately from github.com/niiutaa/maskguard; see CONNECTOR.md).

Every hook that guards data has onFailure "block": if the helper is not running, prompts are blocked and
tools are refused, so nothing unmasked is sent.

Run from the repository root:  python3 tools/build_connector_edition.py
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "connector-edition"
PLUGIN = "maskguard"
SERVER = "helper"  # must match maskguard.helper.SERVER_NAME
SERVER_REF = f"plugin:{PLUGIN}:{SERVER}"
PRIVACY_URL = "https://github.com/niiutaa/maskguard/blob/main/PRIVACY.md"
COMMANDS = {
    "status": "Show what maskguard has hidden in this session",
    "preview": "Show how text would be masked, without sending anything",
    "vault": "List this session's placeholders (values only with --reveal, shown only to you)",
    "add-term": "Always hide this text (for example a client's name)",
    "allow": "Never hide this text",
    "forget": "Delete this session's (or every session's) stored values",
    "mask-file": "Make a masked copy of a file, to attach in Claude chat",
    "restore-file": "Put real values back into a file from Claude chat",
    "pad": "Link to the mask pad for Claude chat",
    "help": "List maskguard commands",
}
DOCS = ["LICENSE", "COMMERCIAL.md", "PRIVACY.md"]

# event -> (tool, hook input fields, timeout, onFailure, matcher)
HOOKS = {
    "SessionStart": ("session_start", ["session_id", "source"], 15, None, None),
    "UserPromptSubmit": ("check_prompt", ["session_id", "prompt", "cwd"], 60, "block", None),
    "PreToolUse": ("restore_tool_input", ["session_id", "tool_name", "tool_input", "cwd"], 120, "block", "*"),
    "PostToolUse": ("mask_tool_output", ["session_id", "tool_name", "tool_response"], 30, "block", "*"),
    "MessageDisplay": ("reveal_reply", ["session_id", "message_id", "delta", "final"], 10, None, None),
    "SessionEnd": ("session_end", ["session_id"], 5, None, None),
}

COMMAND_BODY = """---
description: {desc}
{hint}---
<!-- maskguard runs this command on the user's computer (through its UserPromptSubmit hook and the
     maskguard helper) and blocks the prompt, so neither the command nor its output reaches the model.
     This body is only seen if that hook is not active. -->
The user ran `/maskguard:{name}`, but maskguard's hook did not handle it, so maskguard is probably not active in this session. Tell the user, in one or two sentences, that maskguard commands run only on their own computer through the maskguard helper, and that they can check it with `maskguard-helper status` in a terminal. Do not run any commands or tools yourself, and do not repeat any values from the arguments.
"""
HINTS = {"preview": "<text>", "vault": "[--reveal]", "add-term": "\"<text>\" [--type T]", "allow": "\"<text>\"",
         "forget": "[--all]", "mask-file": "<file>", "restore-file": "<file>"}


def hooks_json() -> dict:
    out = {}
    for event, (tool, fields, timeout, on_failure, matcher) in HOOKS.items():
        h = {"type": "mcp_tool", "server": SERVER_REF, "tool": tool,
             "input": {f: "${" + f + "}" for f in fields}, "timeout": timeout}
        if on_failure:
            h["onFailure"] = on_failure
        group = {"hooks": [h]}
        if matcher:
            group = {"matcher": matcher, **group}
        out[event] = [group]
    return {"description": "maskguard connector: every hook asks the maskguard helper on this computer "
                           "(127.0.0.1). If the helper doesn't answer, prompts and tools are blocked.",
            "hooks": out}


def quoted(v: str) -> str:
    """A front matter value the directory's check and Claude Code read the same way."""
    return json.dumps(v, ensure_ascii=False)


def manifest() -> dict:
    base = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
    return {
        "name": PLUGIN,
        "displayName": "maskguard",
        "version": base["version"],
        "description": ("Needs the free maskguard helper app on your computer. Hides emails, phone and card "
                        "numbers, IDs, addresses, passwords and keys behind placeholders before Claude sees "
                        "them, shows you every substitution and restores real values in edits and on screen. "
                        "All masking runs in the helper on your computer; until it runs, prompts are blocked."),
        "author": base["author"],
        "license": base["license"],
        "keywords": ["privacy", "pii", "masking", "security"],
        "homepage": base["homepage"],
        "repository": base["repository"],
        "privacyPolicyUrl": PRIVACY_URL,
        "userConfig": {
            "helper_url": {
                "type": "string",
                "title": "maskguard helper address",
                "description": "Shown by `maskguard-helper setup` on your computer, normally http://127.0.0.1:8791/mcp",
                "default": "http://127.0.0.1:8791/mcp",
                "required": True,
            },
            "helper_key": {
                "type": "string",
                "title": "maskguard helper key",
                "description": "Shown by `maskguard-helper setup`. Kept in Claude Code's credential store.",
                "sensitive": True,
                "required": True,
            },
        },
        "mcpServers": {
            SERVER: {
                "type": "http",
                "url": "${user_config.helper_url}",
                "headers": {"Authorization": "Bearer ${user_config.helper_key}"},
            }
        },
    }


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / ".claude-plugin").mkdir(parents=True)
    (OUT / ".claude-plugin/plugin.json").write_text(json.dumps(manifest(), indent=2, ensure_ascii=False) + "\n")
    shutil.copyfile(ROOT / ".claude-plugin/icon.png", OUT / ".claude-plugin/icon.png")
    (OUT / "hooks").mkdir()
    (OUT / "hooks/hooks.json").write_text(json.dumps(hooks_json(), indent=2) + "\n")
    (OUT / "commands").mkdir()
    for name, desc in COMMANDS.items():
        hint = f"argument-hint: {quoted(HINTS[name])}\n" if HINTS.get(name) else ""
        (OUT / "commands" / f"{name}.md").write_text(
            COMMAND_BODY.format(name=name, desc=quoted(desc), hint=hint))
    (OUT / "skills/masked-text").mkdir(parents=True)
    shutil.copyfile(ROOT / "skills/masked-text/SKILL.md", OUT / "skills/masked-text/SKILL.md")
    for rel in DOCS:
        shutil.copyfile(ROOT / rel, OUT / rel)
    shutil.copyfile(ROOT / "tools/README.connector.md", OUT / "README.md")

    files = sorted(p.relative_to(OUT).as_posix() for p in OUT.rglob("*") if p.is_file())
    print(f"built {OUT.relative_to(ROOT)}: {len(files)} files")
    for f in files:
        print("  " + f)


if __name__ == "__main__":
    main()
