# maskguard

maskguard keeps your personal data and secrets away from Claude. It finds emails, phone numbers, card numbers, passwords, API keys and anything else you tell it to hide, and swaps each one for a placeholder such as `<<EMAIL_1>>` before Claude sees it. You still read, and your tools still use, the real values. **Claude only sees placeholders; you see real values.** All of it runs on your computer.

It works in four places:

| Where | How | What's masked automatically | Your Claude account? |
|---|---|---|---|
| **Claude app, Code tab** (and Claude Code anywhere) | Plugin hooks, on by default | Your prompts (stopped and masked before sending), files and command output Claude reads; real values put back in edits, commands and in replies on screen | Yes, no extra setup |
| **Claude chat, ChatGPT and other Mac apps** | The maskguard window, added with `/maskguard:window` | You type in the window (⌃⌥M) and paste the masked text; copied replies open with real values | Yes |
| **Claude app, Chat** | The mask pad, a page that opens inside Claude | You paste the masked text yourself; paste the reply back to read it with real values | Yes |
| **Claude Code in a terminal, fully automatic** | A local proxy (optional) | Everything Claude Code sends and receives, with an optional review step | Yes |

## Requirements

- **Claude Code or the Claude desktop app** on macOS or Linux.
- **Python 3.9 or newer**, which macOS includes with Apple's command line tools (`xcode-select --install`). No packages to install for the Code tab. The optional proxy needs Python 3.11 and `/maskguard:setup`.

## Install

**In the Claude app:** open the plugin settings, choose **Add marketplace**, enter `niiutaa/maskguard` and sync, then install **maskguard**. The app warns you to add only marketplaces you trust; this one is maintained by the author, Nikita.

**In Claude Code:**

```
/plugin marketplace add niiutaa/maskguard
/plugin install maskguard@maskguard
```

**Plugin or skill?** Use the plugin, as above: it's the main version, and Claude can update it for you. The same program also comes as a [skill](https://github.com/niiutaa/maskguard/tree/main/skill-edition), a zip for people who prefer one or can't add a marketplace; it installs the Mac window by itself. Don't install both.

A directory edition, for the Claude plugin directory, is built from this repository into `directory-edition/` (`python3 tools/build_directory_edition.py`). It has the same Code-tab masking, without the terminal proxy.

That's all. Start a new session in the Code tab and maskguard is on. `/maskguard:status` shows what it has hidden so far; `/maskguard:help` lists the commands.

## Using it in the Code tab

**When your prompt contains private data,** maskguard stops it before it's sent and shows you what it found:

```
🔒 Found 2 private values. Your prompt was NOT sent.

   jane.doe@example.com  →  <<EMAIL_1>>
   4111 1111 1111 1111   →  <<CREDIT_CARD_1>>

Masked prompt:

Email <<EMAIL_1>> that card <<CREDIT_CARD_1>> was charged

✅ The masked prompt is on your clipboard: paste it (⌘V / Ctrl+V) and press Enter.
```

Paste and send. Claude works with the placeholders; its reply shows the real values on your screen. Prompts with nothing private go straight through.

**Everything else is automatic:**
- **Files and command output** that Claude reads are masked before Claude sees them.
- **PDF, Word, Excel and PowerPoint files** that Claude opens with Read are replaced by their masked text. One that can't be checked, such as a scan, is refused.
- **Files attached with `@`** skip Claude Code's tool hooks. If one holds private data or is a document, maskguard stops the prompt and gives you the same prompt without the `@`, so Claude opens the file the masked way.
- **Tool calls** (edits, new files, shell commands) get the real values put back just before they run, so your files contain real data. Your normal permission prompts still appear.
- **Text for another session** (when Claude starts a session or writes to one) keeps its placeholders, with long numbers that only maskguard on this computer can turn back. No private value is sent, and the other session isn't stopped by one.
- **Claude's replies** show real values on your screen. The conversation itself, and what Claude sees, keep the placeholders.
- **The same value always gets the same placeholder** for the whole session.

**Commands** (they run on your computer; neither the command nor its output is sent to Claude):

| Command | What it does |
|---|---|
| `/maskguard:status` | What has been hidden in this session |
| `/maskguard:preview <text>` | Show how text would be masked |
| `/maskguard:add-term "<text>" [--type T]` | Always mask a name, client, project… (saved) |
| `/maskguard:allow "<text>"` | Never mask this text (saved) |
| `/maskguard:vault [--reveal]` | The placeholders in this session; `--reveal` shows the values, only to you |
| `/maskguard:forget [--all]` | Delete this session's (or every session's) stored values |
| `/maskguard:mask-file <file>` | Make a masked copy of a file, to attach in chat |
| `/maskguard:restore-file <file>` | Put real values back into a file from chat |
| `/maskguard:window` | Install and open the Mac window for Claude chat, ChatGPT and other apps (`remove` takes it away) |
| `/maskguard:pad` | Open the mask pad in your browser, for Chat |
| `/maskguard:business on` / `off` | Disguise money amounts in this session, so that Claude can still analyse a report |

Settings live in `~/.maskguard/config.toml` (created by you, optional): `copy_masked_prompt = false` stops the clipboard copy, `hook_mode = "off"` turns maskguard off without uninstalling.

## Business mode: reports with money figures

By default maskguard leaves business figures alone. Before you share a report you'd rather not show openly, type `/maskguard:business on`. In that session:

- Every money amount reaches Claude multiplied by one secret number, marked with ¤ ($8.42M might become ¤$14.602M). Sums, differences, growth and margins stay right, so Claude can still analyse the report. In the reply you see the real amounts, underlined, also the ones Claude worked out itself.
- The company's name in the report's title is hidden. Add other names with `/maskguard:add-term`.
- Program code and web pages are left as they are. Salaries stay fully hidden.

**It is a disguise, not secrecy.** Percentages, counts and the text stay visible, anyone who knows one real amount can work out the rest, and an amount with no currency sign or money word near it can be missed. Claude can't judge how big the amounts are. Check important figures against your file: if Claude forgets the mark, an amount may stay disguised; maskguard warns you where it can tell. For something truly secret, don't share it at all.

`/maskguard:business off` stops it. Use a new session for a report you don't want disguised. Not available in Chat, the mask pad or masked copies of files.

## Claude chat: masking on your Mac

Claude chat can't run a plugin's hooks, so nothing there is masked automatically. Type `/maskguard:window` once in the Code tab (or run `scripts/maskguard-helper install-menu` in Terminal) to add these to your Mac:

- **Text:** select what you typed and press **⌘⇧H** before you send it (or use Services → Mask with maskguard). The selection is replaced; the masked text is also copied, so ⌘V works where an app doesn't allow replacing.
- **Files:** in Finder, right-click a file and choose **Mask file with maskguard** (under Quick Actions or Services). Attach the copy that ends in "(masked)".
- **Replies:** select Claude's reply and press **⌘⇧U** (or use Services → Show real values with maskguard). For a file Claude made, use **Restore file with maskguard** in Finder.
- **A window to write in:** see the next section. Without Apple's command line tools you get a simpler **maskguard** app instead, which masks copied text: press ⌘C, open it, press ⌘V.

The Claude app has no Services in its right-click menu; there they are in the menu bar, under **Claude → Services**.

Masked copies of PDF, Word, Excel, PowerPoint, RTF and ODT files are plain text, so pictures, author names and revision history are left out. Text files (txt, md, csv, json, code) keep their type. Pictures, scanned PDFs and password-protected files can't be checked, so no copy is made. Chat placeholders are numbered from 1001, so they can't be confused with a Code session's. **Look over a masked copy before attaching it:** names in free text are easily missed.

### The maskguard window: for Claude chat, ChatGPT and other apps

Open **maskguard** (in the Applications folder of your home folder). A shield appears in the menu bar, and **⌃⌥M** (Control+Option+M) opens the window over any app.

Without the automatic check, or for very sensitive text:

- **Write:** type your message there instead of in the AI app, so the app never gets the real text, not even as a draft. Below it you see what the AI will get. Press **Enter**: the masked text is copied, and you paste it with **⌘V** and send it yourself. If masking fails, nothing is copied.
- **Read:** copy the AI's reply and press **⌃⌥M**. The window shows it with the real values underlined. Only you see this.
- **Names:** names in free text are easily missed. Select one in the upper box and press **Always hide selected**.

#### Automatic check before sending

The first time you open it, maskguard asks whether to check your messages in the Claude app's chat and in ChatGPT. Say yes and allow **maskguard** under System Settings → Privacy & Security → Accessibility. Then type in those apps as usual:

- **Text:** press Enter or click Send. maskguard holds the message and checks it. Nothing private: it's sent as usual. Otherwise the window opens with the masked text; **Enter** there puts the masked text into the app and sends it, **Esc** sends nothing.
- **Files:** paste a file (⌘V), drop it on the app, or use the app's attach button. When the app opens its window for choosing a file, maskguard closes it and opens its own. It makes a masked copy, shows how much it hid, and attaches the copy. Your file doesn't change. Pictures and scans can't be checked; they're attached only if you say so.
- **If a file got in some other way,** the message is held when you send it, and you decide. The app may have uploaded the file already by then.
- **Pasted text** is masked as you paste it.

If maskguard can't read the message box, or can't confirm that the box holds only masked text, nothing is sent and it tells you. Claude's Code tab is left to the plugin.

The shield in the menu bar shows the state: filled = messages are checked; with an exclamation mark = **not** checked, because the permission is missing. After an update macOS asks for the permission again.

Its limits:

- **Drafts.** An AI app may save what you type before you press Enter; maskguard can't prevent that. For anything very sensitive, write in the window (⌃⌥M) instead.
- **Ways around it.** Voice, screenshots made by the app itself, menu commands such as Edit → Paste, and Send buttons that maskguard doesn't recognise aren't covered. AI websites in a browser aren't covered either.
- **It must be running.** When maskguard is closed, nothing is checked. It opens when you log in, unless you switch that off.

#### Real values in replies

**Show real values in replies (only to me)** in the shield's menu draws the real values, underlined on green, over the placeholders in the AI app. Point at a shortened value to see all of it. They're drawn in a window of maskguard's own: the app and the AI still have only the placeholders.

- For this maskguard reads the text on the visible page. It keeps only the values, in memory, while this is on.
- The message box keeps its placeholders, so you see what will be sent.
- **The app's own buttons still use placeholders**, for example Copy or Send via Gmail. To get a text with the real values, copy it, press **⌃⌥M** and choose **Copy with real values**.
- Screenshots and shared screens can show the values. maskguard asks macOS to leave them out, but newer versions of macOS don't always do that. Switch this off before you share your screen or let an AI look at it.

**Copy a check report** in the menu copies what maskguard recognises in the app you used last, and what it did lately: kinds of controls and events, and counts. No text and no file names.

#### The shield's menu

- **Check messages and files before they're sent** switches the automatic check on or off. With the permission, maskguard sees your key presses and, in the AI apps only, the message box (and the page, if real values are shown in replies). It uses them only for this check, stores no keys and sends nothing.
- **Let maskguard paste for me** is the same permission without the check: Enter in the window pastes the text into the app.
- **Mask copied text in AI apps** (off at first) masks what you copied while Claude or ChatGPT is in front, and gives the original back when you leave. Other apps can be added: open the app, then the shield's menu. It covers copied text only, not typing, files or pictures. Leave it off if you paste private data into Claude's Code tab: the plugin masks there already, and can't restore placeholders made here.
- **Open at login**.

The app is compiled on your Mac from `window.swift`, `gate.swift` and `reveal.swift` in `src/maskguard`.

## Using it in Chat: the mask pad

Plugins can't change what you type in Chat, so maskguard gives you the **mask pad**: a page that opens inside the Claude app ([open the mask pad](https://claude.ai/artifact/WarvbpAGzBpAL8pkQsYd5G), or `/maskguard:pad`).

1. Type or paste your message. Every private value is highlighted as a placeholder; click one to keep that value as it is, or select text and press **Mask selected text**.
2. Press **Copy masked text** and paste it into Chat.
3. Paste Claude's reply into **Read Claude's reply** to see it with your real values.

The pad uses the same detection rules as the plugin, runs entirely in the page and sends nothing anywhere. To let you switch to Claude and come back (handy on a phone), it remembers the real values in your browser on that device for 24 hours; untick "Remember real values" or press "Forget now" to keep them only while the page is open. On a phone it shows two steps, Mask my text and Read reply, with a bar at the bottom to switch. The same file is in the plugin as `pad/maskpad.html` if you'd rather open it from disk.

## Full automatic mode: the proxy (optional)

For Claude Code in a terminal, a local proxy can mask every request automatically, with an optional review step. Claude Code must be started with `ANTHROPIC_BASE_URL` pointing at it, which the Claude desktop app doesn't allow. When maskguard detects it is running behind the proxy, the Code-tab hooks step aside.

1. `/maskguard:setup` installs the proxy's pinned Python packages into `~/.maskguard/venv` (from `requirements.lock`, Python 3.11+, a minute or two, logged to `~/.maskguard/setup.log`). Add `--ner` for the optional name detector (spaCy, about 300 MB). Nothing is installed unless you run it.
2. Start it and restart Claude Code through it:

```bash
scripts/maskguard start
ANTHROPIC_BASE_URL=http://127.0.0.1:8787 claude
```

To require the proxy and block anything not going through it, set `hook_mode = "block"` (or `"warn"`).

In a second terminal, run `maskguard review`, or open the page from `maskguard open`. With the default `review.mode = "typed"`, every prompt you type is held until you approve it:

- **Web page:** highlighted spans. Click a highlight to unmask a false positive. Select text to add a mask. "always" / "never" buttons save the term to `~/.maskguard/dictionary.toml`. ⌘/Ctrl+Enter approves.
- **Terminal:** `u 3` toggles span 3. `m Bob --type PERSON` masks text. `m 0:10-20` masks an offset range. `s` sends, `r` rejects, `f` shows the full payload.
- **Inside Claude Code:** `/maskguard:review`, `/maskguard:mask …`, `/maskguard:unmask N`, `/maskguard:send`. The UserPromptSubmit hook runs these locally and blocks the prompt, so the command and its output reach only you, never the model. Claude Code queues new input while a request is in flight, so to approve the request that is currently held, use the web page or the second terminal.

Other commands: `/maskguard:status`, `/maskguard:preview <text>` (shows the masked text and sends nothing), `/maskguard:add-term <term> [--type T]`, `/maskguard:allow <term>`, `/maskguard:vault` (types and counts; `--reveal` shows values, only to you), `/maskguard:open`.

### Developing maskguard

```bash
python3.11 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/python -m pytest
claude --plugin-dir .            # load this checkout as a plugin
```

People install the plugin from `plugin/`, a copy without the other editions. After a change, run `python3 tools/build_plugin.py`; a test fails if the copy is out of date.

## Example prompts

In the Code tab, with maskguard installed:

1. `/maskguard:preview Call Jane at +1 415 555 0134 or jane.doe@example.com` shows `Call Jane at <<PHONE_1>> or <<EMAIL_1>>` and sends nothing.
2. `Write a short follow-up email to jane.doe@example.com about invoice 4111 1111 1111 1111` is stopped and masked; paste and send the masked version, and the draft you read has the real address and card number. Claude only saw `<<EMAIL_1>>` and `<<CREDIT_CARD_1>>`; check with `/maskguard:vault`.
3. `/maskguard:add-term "Project Falcon" --type CODENAME`, then `Summarise the risks of Project Falcon in three bullets`: Claude sees `<<CODENAME_1>>`, you read "Project Falcon".
4. Ask Claude to read a `.env` file: it sees `DB_PASSWORD=<<SECRET_1>>`, and if it edits the file, the real password is written back.

## Data handling and privacy

- **Everything stays on your computer.** maskguard has no telemetry and no server. In the Code tab it makes no network calls at all. Only `/maskguard:pad` opens a web page, the mask pad, in your browser; nothing you typed is added to its address. The optional proxy forwards only the masked request to the upstream you configure (`api.anthropic.com` by default). `/maskguard:setup` downloads packages from PyPI (and the spaCy model from GitHub with `--ner`) only when you run it. The mask pad runs in the page and is blocked from making network requests.
- **Where the real values are kept:** in a small maskguard process on your computer that the hooks start. It listens on a private socket file that only your user can open, and keeps each session's values apart. On macOS it also saves each session's values in your login **Keychain**, which encrypts them, so they survive a restart; they're deleted 30 days after the session was last used (`keep_days` in `[vault]`, or `0` to delete when the session ends). `/maskguard:forget` deletes the current session's values now, `/maskguard:forget --all` every session's. Set `keychain = false` under `[vault]` to keep values in memory only. On Linux values are kept in memory only.
- **What it writes to disk:** your settings and always/never terms (`~/.maskguard/config.toml`, `dictionary.toml`), a list of which sessions have values in the Keychain and when they were last saved (`sessions.json`, no values), and a log without real values. Note that Claude Code's own session files on your computer contain what you typed.
- **Deleting your data:** run `/maskguard:forget --all`, then delete `~/.maskguard`. (The Keychain items are named "maskguard session values" in Keychain Access.)
- **Audience:** people using Claude for work; not aimed at under-18s. maskguard reduces exposure but is not a compliance guarantee: see the limitations below.

## Support

Report problems and ask questions in this repository's GitHub issues. Please never paste real personal data or secrets into an issue; use `/maskguard:preview` output instead.

## What gets masked

| Part of a `/v1/messages` request | Handling |
|---|---|
| `system` (string or blocks) | masked |
| user and assistant `text` blocks, string content | masked |
| `tool_result` content (string or blocks) | masked |
| `tool_use.input` in history (every string value) | masked |
| `document` with text or content source, titles, citations | masked |
| unknown block types | every string value masked (fail safe) |
| `thinking` / `redacted_thinking` | passed through untouched. They are signed by the API, so editing them would break the conversation. They only ever contain placeholders. |
| images, base64/URL PDFs, files | `attachments = "strip"` (default) replaces them with a note. `"block"` rejects the request. `"allow"` sends them raw. **No OCR.** |
| `tools` definitions, `model`, `metadata` | not masked |

Responses, both JSON and SSE streams, are unmasked in text blocks and in tool_use input (`input_json_delta`, with values JSON-escaped correctly). A placeholder split across stream chunks is held back until it completes or is ruled out, at most 64 characters, so streaming stays low-latency. `/v1/messages/count_tokens` is masked. The OpenAI-compatible `/v1/chat/completions` route covers messages, content parts and `tool_calls` arguments, streaming or not. Other GET routes pass through. Other POST routes are forwarded only if no detector fires.

**Detectors:** emails, phone numbers, credit cards (Luhn), IBAN (mod-97), US SSN, UK NINO and national IDs found by context ("tax id: …"), passport numbers found by context, IPv4/IPv6 (except loopback), credentials in URLs, private-key blocks, JWTs, known API-key formats (Anthropic, OpenAI, AWS, GitHub, Slack, Google, Stripe, GitLab, npm, HF), `password=`/`token:`/`Bearer` assignments, values announced by a label (dates of birth after "born"/"DOB", card expiry and CVV, usernames, logins, passwords and PINs, account numbers, "launch/access/verification code is …"), basic street addresses, self-introduced names ("I am …", "my name is …"), Russian company and personal details (company names after АО/ООО/ПАО and similar, ИНН, КПП, ОГРН, СНИЛС, БИК, bank accounts, registration numbers, passport series and number, full names with patronymic or initials, «меня зовут …», and postal addresses), high-entropy tokens, your dictionary terms, and every value already in the vault. NER for names, orgs and places is optional and off by default (see [NER](#ner-names-organisations-places)). When matches overlap, the longest one wins. It also hides names next to an email or phone number or after a title, greeting or label; company names ending in Inc., LLC, Ltd or GmbH; local phone numbers; Telegram, Instagram, LinkedIn and other accounts; postcodes and labelled coordinates; contract, invoice, policy, driving licence and medical record numbers; VINs and licence plates; MAC addresses, IMEIs and serial numbers; SWIFT, routing and sort codes; salaries and diagnoses after a label; crypto wallets and seed phrases; keys of many more services, webhook and signed links; and internal host names. It also goes by field names in data: `"ssn": …`, `DB_PASS=…`, `<dob>…</dob>`, a `salary` column; by common first names followed by a surname; by medicines and allergies; and by ways to say a thing in a sentence ("call me at …", "the password for … is …", "I earn … a month").

**Placeholders:** `<<TYPE_N>>`. The same value always gets the same placeholder within a session, so `<<PERSON_1>> emailed <<PERSON_2>>` stays coherent and prompt caching keeps working: identical input gives an identical payload. Any text in the input that already looks like a placeholder is itself masked as `<<LITERAL_n>>`. So every placeholder the model sees was minted by maskguard, and unmasking can't be spoofed by input text. If the model alters a placeholder (`<< email_1 >>`), it is still restored, and a warning counter goes up (`maskguard status`).

## Review semantics

- **Modes:**
  - `all`: hold any request whose newest message has content not yet reviewed.
  - `typed` (default): hold typed prompts, plus tool results where a detector fired.
  - `off`: never hold.
- **Byte-for-byte:** the preview shows the exact masked bytes, with sha256 and size. Approval must quote that sha256, and those same bytes are forwarded. If anything changed after you looked (an edit, or a dictionary change from another window), the approval is refused.
- **Fails closed:** timeout, rejection, a client disconnect, proxy shutdown, a detector crash, or a `strictness = "block"` hit all reject the request with a 403. Nothing raw is ever sent. 403 is not retried by Claude Code, so you won't be prompted in a loop.
- **Decisions are remembered** per text segment (by content hash). Later turns and Claude Code's helper requests re-mask the same text the same way and don't ask again.

## Security notes

- The proxy binds to loopback only. The review/control API runs on a separate random port, never on the port the model traffic uses.
- Every control call needs a per-session token (`~/.maskguard/runtime.json`, mode 0600). Requests with a foreign Origin, a cross-site `Sec-Fetch-Site`, or a foreign Host are rejected (protects against DNS rebinding). No CORS headers are sent, and the page is served with a strict CSP and `X-Frame-Options: DENY`.
- Auth headers (`x-api-key`, `Authorization`, `anthropic-*`) pass through untouched. maskguard only connects to the upstream URLs you configure. No telemetry.
- Real values are never logged: only types and counts. The vault lives in memory unless `vault.persist = true`. Then it is Fernet-encrypted on disk with a key in the macOS Keychain (`keyring` on other OSes). That needs `pip install 'maskguard[vault]'`.
- **Hooks fail closed.** If the proxy isn't running, or `ANTHROPIC_BASE_URL` doesn't point at it, `UserPromptSubmit` blocks the prompt and `PreToolUse` (Read/Bash/Grep/Glob/WebFetch) denies the tool. A crash in the hook also blocks. `hook_mode = "warn"` downgrades this to a visible warning.

## Threat model

**Protects against:** your personal data and secrets reaching the model provider through prompts, files Claude reads, command output, CLAUDE.md, or conversation history. That covers accidental pastes, secrets in files, and customer data in logs.

**Does not protect against:** a compromised local machine, since the proxy sees plaintext locally by design. It also does not cover other programs talking to the API directly without the proxy, or a model that has been told to exfiltrate data through channels other than this API.

## Honest limitations

- **Prompts need one paste in the Code tab.** Claude Code's hooks can stop a prompt but can't rewrite it, so maskguard stops it and gives you the masked version to send. Only the proxy masks prompts without that step.
- **Chat isn't masked automatically.** Plugins can't change Chat messages; use the maskguard window, the right-click actions or the mask pad.
- **Forgotten values can't be restored.** After `/maskguard:forget`, after `keep_days`, or on Linux after a restart, placeholders from earlier in a conversation can't be turned back into values; tool calls that use them are refused rather than run with the wrong data.
- **Detectors miss things.** Regex and entropy rules catch structured data well and free text poorly. Apart from the patterns above (names after a title, greeting or label or next to an email or phone, in a table column headed "Contact", "Employee" or similar, self-introductions, Russian full names and common first names with a surname, company names with a legal form), names on their own, less common names, nicknames, company names and locations are only caught by your dictionary, by manual review, or by the optional NER, and NER misses things too. Review is there because detectors are imperfect.
- **Context can still identify someone.** "The CFO of our 12-person startup in Reykjavík who ran the 2019 marathon" contains no PII token. Masking hides values, not meaning.
- **Masking can reduce answer quality.** The model can't check an email's format, see whether two hostnames share a domain, or use the content of a masked string. Turn individual detectors off where they hurt more than they help.
- **The proxy sees plaintext**, by design. So does Claude Code's local transcript (`~/.claude/projects/…`), which stores unmasked text.
- **Pictures aren't inspected.** This includes screenshots you paste and image files Claude opens. Pictures and documents dropped or pasted into a Code session may not pass through the hooks at all: use a masked copy, or name the file in your prompt instead.
- **Attachments (proxy):** images and PDFs are stripped, not inspected (no OCR). Text inside a screenshot can't be masked. Use `"block"` if you'd rather be told.
- **Tool calls run with real values, including network tools.** That is the point of unmasking, but it means a `WebFetch`, `curl` in Bash, or MCP call that the model writes with `<<EMAIL_1>>` in a URL sends your real email to that third party. Review network tool calls in Claude Code's permission prompts. The prompt shows the real value.
- **Not covered:** MCP servers that call remote services themselves (their traffic doesn't go through the proxy). Tool definitions. Other clients that don't use `ANTHROPIC_BASE_URL`.
- **History edits break the prompt cache:** adding a new always-mask term changes how earlier turns are masked, so the next request misses the cache once.
- **Typed mode adds friction:** every prompt waits for your approval. Use `open_browser = true` and ⌘/Ctrl+Enter, or switch to `off` and rely on the detectors plus `/maskguard:preview`.
- Masking a large conversation cold takes about 0.5 s per MB (measured at 1.3 MB), plus about 12 ms per KB of conversation text when NER is on. Segment results are cached, so later turns take tens of milliseconds. Resuming a long session through a freshly started proxy is the slow case.

## NER (names, organisations, places)

Optional, offline, off by default. Turn it on with `detectors.ner = true`. It needs spaCy and a model, installed once:

```bash
scripts/maskguard setup --ner      # or /maskguard:setup --ner; pinned spaCy + en_core_web_sm 3.8.0. Nothing is downloaded at runtime
```

How it's tuned:
- **Scope:** `[ner] scope = ["user_text", "assistant_text"]` by default, which is what you type and Claude's replies. Tool results and the system prompt are skipped because code produces many false "entities". In a test, 12 KB of Python gave 46 of them, like `JSON` as a person. Add `"tool_result"` or `"system"`, or use `["all"]`, if you need them.
- **Precision first.** Any NER hit goes into the vault and is then masked *everywhere*, so a false hit on, say, "Bash" would garble the conversation. Fenced and inline code is blanked before parsing. Code-shaped entities, camelCase, all-caps "people" and a stoplist (Claude, Anthropic, GitHub, Python…) are dropped. Use **never** in the review page for any other false hit; that also stops the vault from re-masking it.
- **It misses things.** The small model found "Maria Gonzalez", "John Smith", "Lisbon" and "Austin" in testing, labelled "Initech" a place, and missed "Globex Corporation". Put client and project names in the dictionary. Don't rely on NER for them.
- **Cost:** about 12 ms per KB of scanned text on first sight. Results are cached per text segment, so only new messages are scanned on later turns. Masking runs in a worker thread, so other streams aren't stalled.
- **Fails closed:** if NER is enabled but spaCy or the model is missing, every request is blocked.
- **Larger models:** `en_core_web_md`/`lg`/`trf` are more accurate and slower. Set `[ner] model = "..."` after downloading one.

## Layout

```
.claude-plugin/plugin.json   plugin manifest
scripts/maskguard            CLI wrapper (picks ~/.maskguard/venv, then ./.venv)
scripts/try-in-terminal.command   start the proxy and open Claude Code through it
requirements*.lock           exact dependency pins used by `maskguard setup`
commands/*.md                /maskguard:* (run locally by the hook; the body is only a fallback note)
hooks/hooks.json, guard.py   Code-tab masking hooks + local slash-command runner (stdlib only, Python 3.9+)
pad/maskpad.html             the mask pad for Chat (also published as a Claude artifact)
config.template.toml
src/maskguard/
  placeholder.py   grammar, tolerant matcher, streaming prefix test
  detectors/       patterns.py (regex+validators, entropy), more.py (rule table shared with the mask pad: run tools/sync_pad.py after a change), ner.py (spaCy, scoped + filtered), engine (__init__.py), base.py
  inapp.py         the local process that holds each session's values for the hooks (Unix socket)
  keychain_store.py  saves each session's values in the macOS Keychain (via `security`, never on a command line)
  _toml.py         TOML reader for Python < 3.11
  vault.py         mapping, unmask, encrypted persistence
  masker.py        request → segments → spans → masked bytes; review candidates
  stream.py        SSE parser, streaming unmasker (Anthropic + OpenAI)
  review.py        hold queue, edits, sha-checked approval, timeouts
  proxy.py         model-facing Starlette app
  control.py       token-guarded review API; webui.html
  server.py, cli.py
tests/             detectors, hypothesis round-trip, streaming splits, proxy integration, review, control security, hooks
```

Run the tests with `.venv/bin/python -m pytest -q`.

## License

Free for personal, non-commercial use. Companies and other organizations can evaluate maskguard free for 30 days; after that, commercial use needs a paid license. Copyright (c) 2026 Nikita. All rights reserved: copying, modifying or redistributing maskguard is not allowed without written permission. See [LICENSE](LICENSE), and [COMMERCIAL.md](COMMERCIAL.md) for plans, support and custom detection rules.
