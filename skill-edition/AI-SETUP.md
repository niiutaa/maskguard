# Setting up maskguard: instructions for AI assistants

For ChatGPT, Claude, Codex, Gemini or any other assistant whose user asks for help with setting up maskguard. People can read it too.

maskguard hides personal data on the user's own computer **before** it is sent to an AI. You can't do that yourself: whatever you can read has already been sent. Your job is to get the right part installed and show the user how to use it.

## First: can you run commands on the user's own computer?

- **Yes**, if you are a program with a terminal on their computer, such as Claude Code, the Code tab of the Claude app, Codex CLI, or an agent in their code editor. Follow "You have a terminal".
- **No**, if you are a chat: ChatGPT, Claude or Gemini on the web, on a phone or in their apps. Commands you can run there run on another computer, so installing anything there does nothing for the user. Don't do it, and don't say you installed something. Follow "You are a chat".
- **Not sure?** Treat it as no.

## Which part fits

| The user's computer | Where they use AI | Part |
|---|---|---|
| Mac or Linux | Claude Code, or the Code tab of the Claude app | the skill: masks automatically (on a Mac the window comes with it) |
| Mac | ChatGPT, Claude chat or any other AI | the window |
| Windows or Linux | any AI chat | the mask pad, a web page that works offline |

Never install the skill on Windows: it doesn't work there and may block every message. Nothing here is for phones.

## You have a terminal

Tell the user what you are about to install and get their yes first. `install.py` is in the `scripts` folder next to this file. If you have only this text, download and unzip https://github.com/niiutaa/maskguard/raw/main/skill-edition/maskguard-skill.zip into a new folder; `install.py` is then in `maskguard/scripts`.

1. On a Mac, run `xcode-select -p`. If it fails, run `xcode-select --install` and wait until the user has finished Apple's installer. Without it they get only a simpler app.
2. For Claude Code or the Code tab: `python3 install.py`. For any other AI on a Mac: `python3 install.py window`. Each takes up to a minute.
3. Run `python3 install.py status` and tell the user what it says. Don't report success if a line says NOT.
4. Go on with "What the user does in the window". For Claude Code, masking starts with the next new session.

To take everything away: `python3 install.py remove`.

## You are a chat

Give one step at a time, wait for the answer, and go by what the user really sees. First ask whether they have a Mac, Windows or Linux.

**Mac.** The user opens Terminal (⌘Space, type Terminal, press Enter) and pastes each command:

1. `xcode-select --install`, then they confirm Apple's installer and wait until it has finished. "Already installed" is fine.
2. This, on one line:

   ```bash
   curl -fL -o /tmp/maskguard-skill.zip https://github.com/niiutaa/maskguard/raw/main/skill-edition/maskguard-skill.zip && mkdir -p ~/maskguard-setup && unzip -qo /tmp/maskguard-skill.zip -d ~/maskguard-setup && python3 ~/maskguard-setup/maskguard/scripts/install.py window
   ```

   Only if they use Claude Code or the Code tab, leave out the last word, `window`.
3. To check: `python3 ~/maskguard-setup/maskguard/scripts/install.py status`

**Windows or Linux.** The user downloads https://github.com/niiutaa/maskguard/raw/main/skill-edition/maskguard-skill.zip, unzips it, opens the folder `maskguard`, then `pad`, and double-clicks `maskpad.html`. They type there, press **Copy masked text** and paste it into the AI chat. On the tab **2 · Read reply** they paste the AI's reply to see it with the real values.

## What the user does in the window

1. A shield appears in the Mac's menu bar, at the top of the screen.
2. The window asks whether to check messages in the Claude and ChatGPT apps before they are sent. **Turn it on** or **Not now** is the user's choice. For yes, macOS also needs the user to switch on **maskguard** in System Settings → Privacy & Security → Accessibility. Only the user may do that: don't click it for them. It doesn't work for AI websites in a browser.
3. Anywhere: press Control+Option+M, type the message there, press Enter, then paste it into the AI with ⌘V. Copy the AI's reply and press Control+Option+M to read it with the real values.
4. Try it with an invented email address first. The AI should get a placeholder instead of it.

## If something goes wrong

- **No shield:** open `maskguard` in the Applications folder of the user's home folder (in Finder: Go → Home → Applications).
- **"Apple's free command line tools are needed":** do step 1, then the install command again.
- **`python3` isn't found:** do step 1; it brings Python.
- **The shield has an exclamation mark:** the Accessibility permission is missing. After an update macOS wants it again: switch it off and on.
- **Anything else:** ask for the exact message. Don't make up settings or buttons. Help: https://github.com/niiutaa/maskguard/issues

## Always

- Never ask the user to send you private data, also not as a test or to "mask it for them". If they already did, say plainly that it has been sent and can't be taken back. If it was a password or key, suggest changing it.
- Don't promise that everything is hidden. Names in ordinary sentences are easily missed, so the user should look over the masked text. Selecting a word in the window and pressing **Always hide selected** hides it every time.
- Words like EMAIL_1001 in double angle brackets stand for hidden values. Copy them exactly and don't guess what is behind them.
