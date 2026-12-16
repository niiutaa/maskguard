# maskguard

**Needs the free maskguard helper app on your computer.** This plugin itself contains no code: it connects Claude Code to the helper, and the helper does the masking on your computer. Until the helper is installed and running, maskguard blocks your prompts and tools, so nothing unmasked is sent.

maskguard keeps your personal data and secrets away from Claude. It finds emails, phone numbers, card numbers, IDs, addresses, passwords, API keys and anything else you tell it to hide, and swaps each one for a placeholder such as `<<EMAIL_1>>` before Claude sees it. You still see, and your files still get, the real values.

## Requirements

- The Claude desktop app (Code tab) or Claude Code 2.1.328 or newer, on macOS (Linux works without the start-at-login step).
- Python 3.9 or newer. macOS includes it with Apple's command line developer tools; see Apple's developer documentation if `python3` isn't available. No Python packages are needed.

## Install

1. **Get the helper.** Download maskguard from its GitHub page, github.com/niiutaa/maskguard (green **Code** button → **Download ZIP**), unzip it and put the folder where it can stay, for example in your home folder.
2. **Set it up.** In Terminal, run `scripts/maskguard-helper setup` from that folder. It creates a private key, starts the helper now and whenever you log in, and shows the address and key.
3. **Install this plugin** and enter that address and key when it asks for its options. The key is kept in Claude Code's credential store.

Start a new session in the Code tab. `/maskguard:status` shows what has been hidden so far.

## How it works

- **Your prompts:** when a prompt contains private data, maskguard stops it, shows what it found, and puts the masked prompt on your clipboard. Press ⌘V and Enter to send the masked version.
- **Files and command output** that Claude reads are masked before Claude sees them.
- **PDF, Word, Excel and PowerPoint files** that Claude opens with Read are replaced by their masked text. One that can't be checked, such as a scan, is refused.
- **Files attached with `@`** skip Claude Code's tool hooks. If one holds private data or is a document, maskguard stops the prompt and gives you the same prompt without the `@`, so Claude opens the file the masked way.
- **Edits and commands** Claude makes get the real values back before they run, with your normal permission prompts.
- **Claude's replies** show the real values again, on your screen only.
- Each of these is a hook that asks the helper at `127.0.0.1` on your computer. If the helper doesn't answer, the prompt or tool is blocked.

## Example prompts

1. `/maskguard:preview Call Jane at +1 415 555 0134 or jane.doe@example.com` shows `Call Jane at <<PHONE_1>> or <<EMAIL_1>>` and sends nothing.
2. `Write a short follow-up email to jane.doe@example.com about invoice 4111 1111 1111 1111` is stopped and masked; send the masked copy, and the draft you read has the real address and card number.
3. `/maskguard:add-term "Project Falcon" --type CODENAME`, then `Summarise the risks of Project Falcon`: Claude sees `<<CODENAME_1>>`, you read "Project Falcon".

## Commands

| Command | What it does |
|---|---|
| `/maskguard:status` | What is protected in this session |
| `/maskguard:preview <text>` | Show how text would be masked, without sending anything |
| `/maskguard:vault [--reveal]` | Placeholders in this session (values only with `--reveal`) |
| `/maskguard:add-term "<text>"` | Always hide this text (for example a client's name) |
| `/maskguard:allow "<text>"` | Never hide this text |
| `/maskguard:forget [--all]` | Delete this session's (or every session's) stored values |
| `/maskguard:mask-file <file>` | Make a masked copy of a file, to attach in chat |
| `/maskguard:restore-file <file>` | Put real values back into a file from chat |
| `/maskguard:pad` | Open the mask pad in your browser, for Claude chat |
| `/maskguard:help` | List the commands |

Commands run on your computer, in the helper; neither the command nor its output reaches Claude.

## Data handling and privacy

- **Nothing is sent to any server of ours.** The plugin talks only to the helper on your own computer (`127.0.0.1`), and the helper makes no network connections. See PRIVACY.md.
- **Where values are kept:** in the helper and a small maskguard process on your computer. On macOS each session's values are also saved, encrypted, in your login Keychain, and deleted 30 days after the session's last use. `/maskguard:forget` deletes them at once.
- **The helper key** protects the helper from other programs and web pages; keep it private. `maskguard-helper setup --new-key` replaces it.
- **Removing it:** `scripts/maskguard-helper uninstall --forget-key`, then `/maskguard:forget --all` before uninstalling the plugin, and delete `~/.maskguard`.
- Not aimed at under-18s.

## Claude chat: masking on your Mac

Claude chat can't run a plugin's hooks, so nothing there is masked automatically. `maskguard-helper setup` adds these actions to your Mac, and they work in any app:

- **Text:** select what you typed and press **⌘⇧H** before you send it (or use Services → Mask with maskguard). The selection is replaced; the masked text is also copied, so ⌘V works where an app doesn't allow replacing.
- **Files:** in Finder, right-click a file and choose **Mask file with maskguard** (under Quick Actions or Services). Attach the copy that ends in "(masked)".
- **Replies:** select Claude's reply and press **⌘⇧U** (or use Services → Show real values with maskguard). For a file Claude made, use **Restore file with maskguard** in Finder.
- **Copied text, in any app:** press ⌘C, then open **maskguard** (in the Applications folder of your home folder; keep it in the Dock). It masks the copied text so you can paste it, or shows a copied reply with its real values.

The Claude app has no Services in its right-click menu; there they are in the menu bar, under **Claude → Services**.

Masked copies of PDF, Word, Excel, PowerPoint, RTF and ODT files are plain text, so pictures, author names and revision history are left out. Text files (txt, md, csv, json, code) keep their type. Pictures, scanned PDFs and password-protected files can't be checked, so no copy is made. Chat placeholders are numbered from 1001, so they can't be confused with a Code session's. **Look over a masked copy before attaching it:** names in free text are easily missed.

## Limitations

- **Pictures aren't inspected.** This includes screenshots you paste and image files Claude opens. Pictures and documents dropped or pasted into a Code session may not pass through the hooks at all: use a masked copy, or name the file in your prompt instead.
maskguard reduces exposure; it is not a guarantee. Names in free text are only caught after a title, greeting or label ("Dear Jane", "Customer: Jane Doe"), next to an email or phone number, in a table column headed "Contact", "Employee" or similar, in self-introductions, as Russian full names, or once added with `/maskguard:add-term`. Claude can't use the content of a hidden value, so some answers may be less specific.

## Support

Report problems in the GitHub issues of github.com/niiutaa/maskguard. Never paste real personal data or secrets into an issue; use `/maskguard:preview` output instead.

## License

Free for personal, non-commercial use. Companies can evaluate it free for 30 days; after that, commercial use needs a paid license. See LICENSE and COMMERCIAL.md. Copyright (c) 2026 Nikita. All rights reserved.
