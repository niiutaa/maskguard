# maskguard, as a skill

**For ChatGPT or another AI chat** you don't need the skill: on a Mac use the maskguard window ("Only the window" below), on any other computer open the [mask pad](https://claude.ai/artifact/WarvbpAGzBpAL8pkQsYd5G) in your browser.

The whole maskguard plugin in one skill folder: automatic masking in the Claude app's Code tab and in Claude Code, all `/maskguard:` commands, and the Mac window for Claude chat, ChatGPT and other apps. Everything runs on your computer.

**If you already have the maskguard plugin, you don't need this.** Claude Code then uses the plugin and leaves the skill's copy off.

## Install

Download [maskguard-skill.zip](https://github.com/niiutaa/maskguard/raw/main/skill-edition/maskguard-skill.zip) and unzip it into your skills folder:

```bash
mkdir -p ~/.claude/skills && unzip -qo ~/Downloads/maskguard-skill.zip -d ~/.claude/skills
```

(If your browser unzipped it already, move the folder `maskguard` into `~/.claude/skills` instead.)

Then start a new session in the Code tab. Masking is on from the first message, and the window installs itself in the background: after about a minute a shield appears in the menu bar. This happens once; if you remove the window, it stays away.

**Or through your Claude account:** upload the zip as a skill, open the Code tab and type "set up maskguard". An uploaded skill can't run anything by itself, so this one step is needed. It copies the skill to the folder above and installs the window.

**Or let your AI help.** Paste this into ChatGPT, Claude or another AI:

> Help me set up maskguard on my computer, step by step. Follow the attached guide.

Attach the file [AI-SETUP.md](AI-SETUP.md) to that message, or paste its text (not every AI can open links). An AI with a terminal on your computer, such as Claude Code or Codex, can install it for you; one that only chats tells you what to do.

**Only the window, without Claude Code:** unzip it anywhere and run `python3 maskguard/scripts/install.py window`. Run that again after an update.

**To update,** download the new zip and do the same again, then start a new session. `/maskguard:window` updates the window; macOS then asks for its permission again.

## What it needs

- Claude Code or the Claude desktop app, on macOS or Linux. The window is for Macs.
- Python 3.9 or newer, and for the full window Apple's free command line tools (`xcode-select --install`). Without them you get a simpler app that masks copied text.

## What it can't do

- **Claude chat has no automatic masking from a skill.** There a skill is only text that Claude reads, after your message was sent. Use the window (⌃⌥M); it can also check your messages in the Claude and ChatGPT apps before they go out, once you allow it under System Settings → Privacy & Security → Accessibility.
- Phones, browsers and cloud sessions aren't covered by the window.
- Names in free text are easily missed. `/maskguard:add-term "name"` always hides one.

## Commands and removing it

`/maskguard:help` lists the commands. `/maskguard:window remove` takes only the window away. To remove everything:

```bash
python3 ~/.claude/skills/maskguard/scripts/install.py remove
```

## More

The skill is built from the [maskguard plugin](https://github.com/niiutaa/maskguard), where everything is documented in full.

Free for personal use; see LICENSE and COMMERCIAL.md.
