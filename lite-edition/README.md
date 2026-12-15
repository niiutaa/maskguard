# maskguard lite

**maskguard lite does not mask anything automatically.** It gives Claude a safe way to open your files: private data is replaced on your own computer, and Claude gets the masked text. What you type into Claude, and files Claude opens in any other way, are not masked. For automatic masking, install the full maskguard from github.com/niiutaa/maskguard.

**The file tools need the free maskguard helper app on your computer.** The plugin itself contains no code. Without the helper only the mask pad link works.

## What it does

- **Claude reads your files masked.** The helper finds emails, phone and card numbers, IDs, addresses, names next to a label, salaries, passwords, API keys and more, and gives Claude placeholders such as `<<EMAIL_50001>>` instead. Works with text, code, CSV, PDF, Word, Excel, PowerPoint, RTF and ODT files.
- **Real values go back in on your computer.** Claude writes a file with the placeholders; the helper saves a copy with your real values and tells Claude only where it is.
- **For text you type**, the mask pad hides private details before you paste them into Claude.

## Requirements

- The Claude desktop app (Code tab) or Claude Code, on macOS (Linux works for everything except PDF, RTF and ODT files). The file tools don't work in Claude chat on the web, which can't reach your computer.
- Python 3.9 or newer. macOS includes it with Apple's command line developer tools. No Python packages are needed.

## Install

1. **Get the helper.** Download maskguard from its GitHub page, github.com/niiutaa/maskguard (green **Code** button, then **Download ZIP**), and unzip it.
2. **Set it up.** In Terminal, run `scripts/maskguard-helper setup` from that folder. It creates two private keys, starts the helper now and whenever you log in, and shows what to enter.
3. **Install this plugin** and enter the address and key shown for **maskguard lite** (the address ends in `/files`).

Don't use this plugin together with the full maskguard, which already does all of this by itself.

## Example prompts

1. `/maskguard-lite:read ~/Documents/customers.xlsx` then `Which customers haven't paid?` Claude works with `<<PERSON_50001>>` and never sees the names.
2. `Read contract.pdf with maskguard and draft a reply letter as reply.txt, then put the real values back.` You get `reply (restored).txt` with the real names.
3. `/maskguard-lite:mask-file ~/Documents/report.docx` makes a masked copy you can attach in Claude chat.

## Commands

| Command | What it does |
|---|---|
| `/maskguard-lite:read <file>` | Claude opens the file with private data hidden |
| `/maskguard-lite:mask-file <file>` | Save a masked copy next to the file |
| `/maskguard-lite:restore-file <file>` | Save a copy with the real values put back |
| `/maskguard-lite:pad` | Link to the mask pad for text you type |

Type only the file's path in these commands. Claude sees what you type, so don't add private details.

## Make it stricter: block the unmasked way

Claude is told to use the masked tool, but it isn't forced to. To stop Claude Code from opening your originals, keep private files in one folder and add this to `~/.claude/settings.json`:

```json
{ "permissions": { "deny": ["Read(~/Private/**)"] } }
```

Claude can then open files in `~/Private` only through maskguard. A shell command can still get around such a rule, so look at the commands you approve.

## Data handling and privacy

- **The plugin talks only to the helper on your own computer** (`127.0.0.1`). The helper makes no network connections, and we receive nothing. See PRIVACY.md.
- **Claude receives** the masked text, the path you gave it, and any text you type yourself.
- **The helper refuses** hidden files and folders (such as `.env` and `.ssh`) and `~/Library`.
- **Values are kept** in the helper and, on macOS, encrypted in your login Keychain. They're deleted 30 days after last use.
- **The key for this plugin** opens only the file tools. They never return a real value and can't reach values hidden in chat or by the full maskguard.
- **Copies:** masked and restored copies are saved next to the original and stay until you delete them. A restored copy holds real values: don't give it to Claude.
- **Removing it:** run `scripts/maskguard-helper uninstall --forget-key` and delete `~/.maskguard`.
- Not aimed at under-18s.

## Limitations

maskguard reduces exposure; it is not a guarantee. Names in the middle of a sentence are easily missed: hide them always by running `scripts/maskguard-helper add-term` in Terminal, which asks for the name. Pictures, scanned PDFs and password-protected files can't be checked, so they're refused.

## Support

Report problems in the GitHub issues of github.com/niiutaa/maskguard. Never paste real personal data or secrets into an issue.

## License

Free for personal, non-commercial use. Companies can evaluate it free for 30 days; after that, commercial use needs a paid license. See LICENSE and COMMERCIAL.md. Copyright (c) 2026 Nikita. All rights reserved.
