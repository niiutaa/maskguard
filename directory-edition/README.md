# maskguard

maskguard keeps your personal data and secrets away from Claude. In the Code tab of the Claude app (and in Claude Code), it finds emails, phone numbers, card numbers, IDs, addresses, passwords, API keys and anything else you tell it to hide, and swaps each one for a placeholder such as `<<EMAIL_1>>` before Claude sees it. You still see, and your files still get, the real values. Everything runs on your computer; nothing is sent anywhere.

## Requirements

- The Claude desktop app (Code tab) or Claude Code, on macOS or Linux.
- Python 3.9 or newer. macOS includes it with Apple's command line developer tools; see Apple's developer documentation if `python3` isn't available. No Python packages are needed.

## How it works

- **Your prompts:** when a prompt contains private data, maskguard stops it, shows what it found, and puts the masked prompt on your clipboard. Press ⌘V and Enter to send the masked version.
- **Files and command output** that Claude reads are masked before Claude sees them.
- **PDF, Word, Excel and PowerPoint files** that Claude opens with Read are replaced by their masked text. One that can't be checked, such as a scan, is refused.
- **Files attached with `@`** skip Claude Code's tool hooks. If one holds private data or is a document, maskguard stops the prompt and gives you the same prompt without the `@`, so Claude opens the file the masked way.
- **Claude's replies** show the real values again, underlined, on your screen only.
- **Edits and commands** Claude makes get the real values back before they run, with your normal permission prompts.
- **Claude chat:** `/maskguard:pad` opens the mask pad, a page that masks text you paste and restores replies.

## Business mode: reports with money figures

By default maskguard leaves business figures alone. Before you share a report you'd rather not show openly, type `/maskguard:business on`. In that session:

- Every money amount reaches Claude multiplied by one secret number, marked with ¤ ($8.42M might become ¤$14.602M). Sums, differences, growth and margins stay right, so Claude can still analyse the report. In the reply you see the real amounts, underlined, also the ones Claude worked out itself.
- The company's name in the report's title is hidden. Add other names with `/maskguard:add-term`.
- Program code and web pages are left as they are. Salaries stay fully hidden.

**It is a disguise, not secrecy.** Percentages, counts and the text stay visible, anyone who knows one real amount can work out the rest, and an amount with no currency sign or money word near it can be missed. Claude can't judge how big the amounts are. Check important figures against your file: if Claude forgets the mark, an amount may stay disguised; maskguard warns you where it can tell. For something truly secret, don't share it at all.

`/maskguard:business off` stops it. Use a new session for a report you don't want disguised. Not available in Chat, the mask pad or masked copies of files.

## What it detects

Emails, phone numbers, credit cards (with checksum), card expiry and CVV, IBANs, national IDs and passports by context, dates of birth after "born" or "DOB", usernames, passwords, PINs and codes after a label, account numbers, IP addresses, credentials in URLs, private keys, JWTs, known API-key formats, `password=` style secrets, street addresses, self-introduced names ("I am …"), Russian company and personal details (company names after АО/ООО/ПАО, ИНН, КПП, ОГРН, СНИЛС, БИК, bank accounts, passports, full names, postal addresses), high-entropy tokens, and your own terms. It also hides names next to an email or phone number, in a table column headed "Contact", "Employee" or similar or after a title, greeting or label; company names ending in Inc., LLC, Ltd or GmbH; local phone numbers; Telegram, Instagram, LinkedIn and other accounts; postcodes and labelled coordinates; contract, invoice, policy, driving licence and medical record numbers; VINs and licence plates; MAC addresses, IMEIs and serial numbers; SWIFT, routing and sort codes; salaries and diagnoses after a label; crypto wallets and seed phrases; keys of many more services, webhook and signed links; and internal host names.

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
| `/maskguard:business on` / `off` | Disguise money amounts in this session, so that Claude can still analyse a report |
| `/maskguard:help` | List the commands |

All commands run on your computer; neither the command nor its output reaches Claude.

## Data handling

- **Where values are kept:** in a small maskguard process on your computer, reachable only by your user. On macOS each session's values are also saved, encrypted, in your login Keychain so they survive a restart, and deleted 30 days after the session's last use. `/maskguard:forget` deletes them at once. On Linux values stay in memory only.
- **What is written to disk:** your settings and always/never terms in `~/.maskguard`, a list of sessions with stored values (no values), and a log without values.
- **Network:** none. maskguard makes no network connections. Only `/maskguard:pad` opens a web page, the mask pad, in your browser; nothing you typed is added to its address.
- **Settings:** optional, in `~/.maskguard/config.toml` (for example `keep_days = 0` under `[vault]` to delete values when a session ends, or `reveal_style = "bold"`).

## Claude chat: masking on your Mac

Claude chat can't run a plugin's hooks, so nothing there is masked automatically. The full edition on GitHub has a small tool, `scripts/maskguard-helper install-menu`, that adds these actions to your Mac:

- **Text:** select what you typed and press **⌘⇧H** before you send it (or use Services → Mask with maskguard). The selection is replaced; the masked text is also copied, so ⌘V works where an app doesn't allow replacing.
- **Files:** in Finder, right-click a file and choose **Mask file with maskguard** (under Quick Actions or Services). Attach the copy that ends in "(masked)".
- **Replies:** select Claude's reply and press **⌘⇧U** (or use Services → Show real values with maskguard). For a file Claude made, use **Restore file with maskguard** in Finder.
- **Copied text, in any app:** press ⌘C, then open **maskguard** (in the Applications folder of your home folder; keep it in the Dock). It masks the copied text so you can paste it, or shows a copied reply with its real values.

The Claude app has no Services in its right-click menu; there they are in the menu bar, under **Claude → Services**.

Masked copies of PDF, Word, Excel, PowerPoint, RTF and ODT files are plain text, so pictures, author names and revision history are left out. Text files (txt, md, csv, json, code) keep their type. Pictures, scanned PDFs and password-protected files can't be checked, so no copy is made. Chat placeholders are numbered from 1001, so they can't be confused with a Code session's. **Look over a masked copy before attaching it:** names in free text are easily missed.

## Limitations

- **Pictures aren't inspected.** This includes screenshots you paste and image files Claude opens. Pictures and documents dropped or pasted into a Code session may not pass through the hooks at all: use a masked copy, or name the file in your prompt instead.
maskguard reduces exposure; it is not a guarantee. Names in free text are only caught after a title, greeting or label ("Dear Jane", "Customer: Jane Doe"), next to an email or phone number, in self-introductions, as Russian full names, or once added with `/maskguard:add-term`. Claude can't use the content of a hidden value, so some answers may be less specific.

## License

Free for personal, non-commercial use. Companies can evaluate it free for 30 days; after that, commercial use needs a paid license. See LICENSE and COMMERCIAL.md. Copyright (c) 2026 Nikita. All rights reserved.

Full edition, including a proxy for Claude Code in a terminal: github.com/niiutaa/maskguard
