# maskguard

maskguard hides personal data and secrets on the user's own computer before Claude sees them. This folder is the whole program: the automatic masking for Claude Code, its commands, and the Mac window for Claude chat, ChatGPT and other apps.

## Setting it up

Do this when the user asks to install, set up, update or remove maskguard, or starts this skill without any other request. Don't do it just because placeholders appear.

- **In Claude Code or the Code tab of the Claude app, on the user's own computer**, run:

  `python3 "${CLAUDE_SKILL_DIR}/scripts/install.py"`

  It takes up to a minute. It copies this folder to `~/.claude/skills/maskguard`, where its masking hooks run in every new session, and installs the Mac window. To take both away, run the same with `remove` at the end. Then run the same with `status` at the end and tell the user in a few words what it says. Masking starts with the next session, not in this one.
- **In Claude chat, on a phone or in a cloud session**, you can't install anything on the user's computer: your commands run on another machine. Don't run the script there. Say so, and ask the user to open the Code tab of the Claude app on their computer and type "set up maskguard". If they don't have it, or use ChatGPT or another AI, guide them step by step with [AI-SETUP.md](AI-SETUP.md).
- **In any other AI program than Claude**, read [AI-SETUP.md](AI-SETUP.md) and follow it instead of the steps above.

[AI-SETUP.md](AI-SETUP.md) also tells what the user does in the window, and what to do if something goes wrong.

## What it does once it is set up

- **Code tab and Claude Code:** automatic. Prompts with private data are stopped and a masked copy is ready to paste; files and command output are masked before you see them; real values are put back in edits, commands and on the user's screen.
- **Claude chat, ChatGPT and other Mac apps:** the window. Control+Option+M opens it; the user writes there and pastes the masked text. It can also check messages in the Claude and ChatGPT apps before they are sent.
- **Commands**, typed by the user, run on their computer and never reach you. `/maskguard:help` lists them: status, preview, vault, add-term, allow, forget, mask-file, restore-file, window, pad and business, and the ones of the optional terminal proxy. You can't run them yourself.

