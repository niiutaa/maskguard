# maskguard

maskguard keeps your personal data and secrets away from Claude. In the Code tab of the Claude app (and in Claude Code), it finds emails, phone numbers, card numbers, IDs, addresses, passwords, API keys and anything else you tell it to hide, and swaps each one for a placeholder such as `<<EMAIL_1>>` before Claude sees it. You still see, and your files still get, the real values. Everything runs on your computer; nothing is sent anywhere.

## Requirements

- The Claude desktop app (Code tab) or Claude Code, on macOS or Linux.
- Python 3.9 or newer. macOS includes it with Apple's command line developer tools; see Apple's developer documentation if `python3` isn't available. No Python packages are needed.

## How it works

- **Your prompts:** when a prompt contains private data, maskguard stops it, shows what it found, and puts the masked prompt on your clipboard. Press ⌘V and Enter to send the masked version.
- **Files and command output** that Claude reads are masked before Claude sees them.
- **Claude's replies** show the real values again, underlined, on your screen only.
- **Edits and commands** Claude makes get the real values back before they run, with your normal permission prompts.
- **Claude chat:** `/maskguard:pad` links to the mask pad, a page that masks text you paste and restores replies.

## What it detects

Emails, phone numbers, credit cards (with checksum), card expiry and CVV, IBANs, national IDs and passports by context, dates of birth after "born" or "DOB", usernames, passwords, PINs and codes after a label, account numbers, IP addresses, credentials in URLs, private keys, JWTs, known API-key formats, `password=` style secrets, street addresses, self-introduced names ("I am …"), Russian company and personal details (company names after АО/ООО/ПАО, ИНН, КПП, ОГРН, СНИЛС, БИК, bank accounts, passports, full names, postal addresses), high-entropy tokens, and your own terms.

## Commands

| Command | What it does |
|---|---|
| `/maskguard:status` | What is protected in this session |
| `/maskguard:preview <text>` | Show how text would be masked, without sending anything |
| `/maskguard:vault [--reveal]` | Placeholders in this session (values only with `--reveal`) |
| `/maskguard:add-term "<text>"` | Always hide this text (for example a client's name) |
| `/maskguard:allow "<text>"` | Never hide this text |
| `/maskguard:forget [--all]` | Delete this session's (or every session's) stored values |
| `/maskguard:pad` | Link to the mask pad for Claude chat |
| `/maskguard:help` | List the commands |

All commands run on your computer; neither the command nor its output reaches Claude.

## Data handling

- **Where values are kept:** in a small maskguard process on your computer, reachable only by your user. On macOS each session's values are also saved, encrypted, in your login Keychain so they survive a restart, and deleted 30 days after the session's last use. `/maskguard:forget` deletes them at once. On Linux values stay in memory only.
- **What is written to disk:** your settings and always/never terms in `~/.maskguard`, a list of sessions with stored values (no values), and a log without values.
- **Network:** none. maskguard makes no network connections.
- **Settings:** optional, in `~/.maskguard/config.toml` (for example `keep_days = 0` under `[vault]` to delete values when a session ends, or `reveal_style = "bold"`).

## Limitations

maskguard reduces exposure; it is not a guarantee. Names in free text are only caught in self-introductions, as Russian full names, or once added with `/maskguard:add-term`. Claude can't use the content of a hidden value, so some answers may be less specific.

## License

Free for personal, non-commercial use. Companies can evaluate it free for 30 days; after that, commercial use needs a paid license. See LICENSE and COMMERCIAL.md. Copyright (c) 2026 Nikita. All rights reserved.

Full edition, including a proxy for Claude Code in a terminal: github.com/niiutaa/maskguard
