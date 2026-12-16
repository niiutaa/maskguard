# maskguard lite

**maskguard lite does not mask anything automatically.** It gives Claude a safe way to open your files: private data is replaced on your own computer, and Claude gets the masked text. What you type into Claude, and files Claude opens in any other way, are not masked. For automatic masking, install the full maskguard from github.com/niiutaa/maskguard.

**The file commands need the free maskguard program, which you install separately on your computer.** This plugin contains only instructions for Claude, no code. Without the program only the mask pad link works.

## What it does

- **Claude reads your files masked.** The program finds emails, phone and card numbers, IDs, addresses, names next to a label, salaries, passwords, API keys and more, and gives Claude placeholders such as `<<EMAIL_50001>>` instead. Works with text, code, CSV, PDF, Word, Excel, PowerPoint, RTF and ODT files.
- **Real values go back in on your computer.** Claude writes a file with the placeholders; the program saves a copy with your real values and tells Claude only where it is.
- **For text you type**, the mask pad hides private details before you paste them into Claude.

## Requirements

- The Claude desktop app (Code tab) or Claude Code, on macOS (Linux works for everything except PDF, RTF and ODT files). The file tools don't work in Claude chat on the web, which can't reach your computer.
- Python 3.9 or newer. macOS includes it with Apple's command line developer tools. No Python packages are needed.

## Install

1. **Install this plugin** from GitHub. It isn't in Claude's plugin directory.
   - In the Claude app: open the plugin settings, choose **Add marketplace**, enter `niiutaa/maskguard` and sync, then install **maskguard-lite** (not **maskguard**, which is the full version).
   - In Claude Code: `/plugin marketplace add niiutaa/maskguard`, then `/plugin install maskguard-lite@maskguard`.
2. **Get the maskguard program.** Download it from its GitHub page, github.com/niiutaa/maskguard (green **Code** button, then **Download ZIP**), and unzip it.
3. **Connect it.** In Terminal, go to that folder and run `scripts/maskguard-helper connect`. It copies the program to `~/.maskguard` and adds its file tools to Claude Code under the name `maskguard-files` (with `claude mcp add`). Keep the download if you want to add your own words to hide or remove the program later.
4. **Start a new session** in the Code tab or Claude Code. Claude may ask for your permission the first time it uses the tools.

Claude Code starts the program when it needs it. There's no server, account or key.

Don't use this plugin together with the full maskguard, which already does all of this by itself.

## Example prompts

1. `/maskguard-lite:read ~/Documents/customers.xlsx` then `Which customers haven't paid?` Claude works with `<<PERSON_50001>>` and never sees the names.
2. `Read contract.pdf with maskguard and draft a reply letter as reply.txt, then put the real values back.` You get `reply (restored).txt` with the real names.
3. `/maskguard-lite:mask-file ~/Documents/report.docx` makes a masked copy you can attach in Claude chat.

## Try it with the sample file

The download has a file with invented data: `lite-edition/examples/sample-customers.md`. No account is needed.

1. Start a new session and type `/maskguard-lite:read` followed by the full path of that file. Claude says that 8 private values are hidden.
2. Ask `Who still owes money, and how much? Write a reminder to them in reminder.txt.` Claude answers with placeholders such as `<<PERSON_50001>>`.
3. Type `/maskguard-lite:restore-file` followed by the full path of `reminder.txt`. Open `reminder (restored).txt` yourself: it holds the invented name.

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

- **Everything is masked on your own computer.** Neither the plugin nor the program makes any network connection, and we receive nothing. See PRIVACY.md.
- **Claude receives** the masked text, the path you gave it, and any text you type yourself.
- **The program refuses** hidden files and folders (such as `.env` and `.ssh`) and `~/Library`.
- **Values are kept** in the program's memory and, on macOS, encrypted in your login Keychain. They're deleted 30 days after last use.
- **The file tools** never return a real value to Claude and can't reach values hidden in chat or by the full maskguard.
- **Copies:** masked and restored copies are saved next to the original and stay until you delete them. A restored copy holds real values: don't give it to Claude.
- **Removing it:** run `claude mcp remove --scope user maskguard-files`, or `scripts/maskguard-helper disconnect` from the download, then delete `~/.maskguard`.
- Not aimed at under-18s.

## Limitations

maskguard reduces exposure; it is not a guarantee. Names in the middle of a sentence are easily missed: hide them always by running `scripts/maskguard-helper add-term` in Terminal, which asks for the name. Pictures, scanned PDFs and password-protected files can't be checked, so they're refused.

## Troubleshooting

- **Claude says the program isn't connected.** Run `scripts/maskguard-helper connect` again from the downloaded folder, then start a new session. `claude mcp list` should show `maskguard-files`.
- **"Claude Code wasn't found."** Open the Code tab of the Claude app once, or install Claude Code, then run `connect` again.
- **`python3` is missing.** On macOS, run `xcode-select --install`. On Linux, install Python 3.9 or newer.
- **A file is refused.** Claude tells you why. Pictures, scanned or password-protected files, hidden files and `~/Library` are always refused. If it says the file can't be read, check in System Settings → Privacy & Security → Files and Folders that Claude or your terminal may open that folder.
- **A value wasn't hidden.** Add it with `scripts/maskguard-helper add-term`, then open the file again in a new session. What Claude has already seen can't be taken back.
- **A placeholder stays in the restored file.** It was changed, made in another tool, or not used for 30 days. Open the original file with maskguard again and redo the step.

## Support

Report problems in the GitHub issues of github.com/niiutaa/maskguard. Never paste real personal data or secrets into an issue. Report security problems privately: see github.com/niiutaa/maskguard/blob/main/SECURITY.md.

## License

Free for personal, non-commercial use. Companies can evaluate it free for 30 days; after that, commercial use needs a paid license. See LICENSE and COMMERCIAL.md. Copyright (c) 2026 Nikita. All rights reserved.
