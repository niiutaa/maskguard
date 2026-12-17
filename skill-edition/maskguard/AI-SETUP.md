# Setting up maskguard: instructions for AI assistants

For ChatGPT, Claude, Codex, Gemini or any other assistant whose user asks for help with setting up maskguard. People can read it too.

maskguard hides personal data on the user's own computer **before** it is sent to an AI. It works with ChatGPT and every other AI chat. You can't hide anything yourself: whatever you can read has already been sent.

## Start here

Ask one question, unless you already know the answer: **"Do you have a Mac?"** Then:

- **Mac: install the maskguard window.** It is a small app made for ChatGPT, Claude chat and other AI apps. Say it like this: "For ChatGPT there is a special maskguard window. You write your message there, it hides the private details, and you paste the safe text here. I'll help you install it." Then go on with "The window on a Mac".
- **Not a Mac (Windows, Linux, Chromebook): send this link to the mask pad:** https://claude.ai/artifact/WarvbpAGzBpAL8pkQsYd5G

  Say it like this: "Open this page. Replace the sample text with yours, press **Copy masked text** and paste it here. To see my answer with the real details, copy it and paste it into the box **Read Claude's reply** further down on that page." Nothing needs to be installed, and no account is needed. The text stays in their browser. The page speaks of Claude, but works the same for ChatGPT and any other AI; on a narrow screen that box is behind the tab **2 · Read reply**. That is all they need: stop here.
- **Claude Code, or the Code tab of the Claude app, on a Mac or Linux:** only for this there is also a skill that masks automatically. Go on with "You have a terminal".

Don't tell a ChatGPT user that maskguard is only for Claude, and don't offer them the skill: it does nothing in ChatGPT. The window and the pad are what they need. Never install the skill on Windows: it may block every message there.

## The window on a Mac: who runs the commands?

- **You are a chat** (ChatGPT, Claude or Gemini on the web, on a phone or in their apps): the user runs them. Any computer or workspace that you can use yourself is not the user's Mac, so installing there does nothing for them. Don't do it, don't say you installed something, and don't mind if you have no internet access: the user's Mac does the downloading. Follow "You are a chat".
- **You have a terminal on the user's own computer** (Claude Code, the Code tab, Codex CLI, an agent in their code editor): you can run them. Follow "You have a terminal".
- **Not sure?** Act as a chat.

## You have a terminal

Tell the user what you are about to install and get their yes first. `install.py` is in the `scripts` folder next to this file. If you have only this text, download and unzip https://github.com/niiutaa/maskguard/raw/main/skill-edition/maskguard-skill.zip into a new folder; `install.py` is then in `maskguard/scripts`.

1. On a Mac, run `xcode-select -p`. If it fails, run `xcode-select --install` and wait until the user has finished Apple's installer. Without it they get only a simpler app.
2. For Claude Code or the Code tab: `python3 install.py`. For any other AI on a Mac: `python3 install.py window`. Each takes up to a minute.
3. Run `python3 install.py status` and tell the user what it says. Don't report success if a line says NOT. The line about Claude Code only matters if they use it.
4. Go on with "What the user does in the window". For Claude Code, masking starts with the next new session.

To take everything away: `python3 install.py remove`.

## You are a chat

Give one step at a time, wait for the answer, and go by what the user really sees. The user opens Terminal (⌘Space, type Terminal, press Enter) and pastes each command:

1. `xcode-select --install`, then they confirm Apple's installer and wait until it has finished. "Already installed" is fine.
2. This, on one line:

   ```bash
   curl -fL -o /tmp/maskguard-skill.zip https://github.com/niiutaa/maskguard/raw/main/skill-edition/maskguard-skill.zip && mkdir -p ~/maskguard-setup && unzip -qo /tmp/maskguard-skill.zip -d ~/maskguard-setup && python3 ~/maskguard-setup/maskguard/scripts/install.py window
   ```

   The file is called "skill", but the last word, `window`, installs only the window.
3. To check: `python3 ~/maskguard-setup/maskguard/scripts/install.py status`. A line that says Claude Code isn't set up doesn't matter for ChatGPT.

If they can't or don't want to install anything, the mask pad works on a Mac too: https://claude.ai/artifact/WarvbpAGzBpAL8pkQsYd5G

## What the user does in the window

1. A shield appears in the Mac's menu bar, at the top of the screen.
2. The window asks whether to check messages in the Claude and ChatGPT apps before they are sent. **Turn it on** or **Not now** is the user's choice. For yes, macOS also needs the user to switch on **maskguard** in System Settings → Privacy & Security → Accessibility. Only the user may do that: don't click it for them. It doesn't work for AI websites in a browser.
3. Anywhere: press Control+Option+M, type the message there, press Enter, then paste it into the AI with ⌘V. Copy the AI's reply and press Control+Option+M to read it with the real values.
4. Try it with an invented email address first. The AI should get a placeholder instead of it.

## If something goes wrong

- **The mask pad's link doesn't open:** the same page is in the zip above. Unzip it, open `maskguard`, then `pad`, and double-click `maskpad.html`.
- **No shield:** open `maskguard` in the Applications folder of the user's home folder (in Finder: Go → Home → Applications).
- **"Apple's free command line tools are needed":** do step 1, then the install command again.
- **`python3` isn't found:** do step 1; it brings Python.
- **The shield has an exclamation mark:** the Accessibility permission is missing. After an update macOS wants it again: switch it off and on.
- **Anything else:** ask for the exact message. Don't make up settings or buttons. Help: https://github.com/niiutaa/maskguard/issues

## Always

- Never ask the user to send you private data, also not as a test or to "mask it for them". If they already did, say plainly that it has been sent and can't be taken back. If it was a password or key, suggest changing it.
- Don't promise that everything is hidden. Names in ordinary sentences are easily missed, so the user should look over the masked text. Selecting a word in the window and pressing **Always hide selected** hides it every time.
- Words like EMAIL_1001 in double angle brackets stand for hidden values. Copy them exactly and don't guess what is behind them.
