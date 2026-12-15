# maskguard privacy notice

Last updated: 16 December 2026. maskguard is made by Nikita (github.com/niiutaa).

**In short: maskguard runs on your computer. We, the makers of maskguard, receive none of your data.**

## What maskguard processes

maskguard reads the text you send to Claude Code and the output of the tools Claude uses (files, command output), to find personal data and secrets and replace them with placeholders. This happens on your own computer:

- **Full edition** (installed from github.com/niiutaa/maskguard): in maskguard's hooks and a small local process.
- **Directory edition / connector** (from the Claude plugin directory): in the maskguard helper, which you install on your computer and which listens only on `127.0.0.1`. The plugin sends hook data only to that address.
- **maskguard lite** (from the Claude plugin directory): in the maskguard program you install on your computer, which Claude Code starts itself, only for the files you ask Claude to open, mask or restore through it. It masks nothing automatically: text you type, and files Claude opens in other ways, reach Claude as they are.
- **Mask pad**: in your browser page.

## What is stored, where, and for how long

- **The real values behind placeholders:** in memory, and on macOS in your login Keychain (encrypted by macOS), so they survive a restart. They're deleted 30 days after the session was last used (you can change this), or at once with `/maskguard:forget`.
- **Your settings and always/never terms:** in `~/.maskguard` on your computer.
- **A log:** in `~/.maskguard`, with counts and types only, never values.
- **Masked copies** of documents Claude opens in a Code session: in `~/.maskguard/masked`, deleted when the session ends. Files you mask or restore with the right-click actions are saved next to the original and stay until you delete them; a restored file holds real values.
- **The helper key** (connector only): in `~/.maskguard/helper.json` and in Claude Code's credential store.

## What is sent elsewhere

- **To us: nothing.** maskguard has no server, no account, no telemetry and no analytics.
- **To Anthropic:** only what Claude Code sends anyway, with the detected values replaced by placeholders. With maskguard lite this applies only to files opened through it.
- **The optional terminal proxy** forwards the masked request only to the upstream you configure (`api.anthropic.com` by default).

## Your choices

You can preview masking (`/maskguard:preview`), turn detectors off, add or allow terms, delete stored values at any time, and uninstall completely by deleting `~/.maskguard` and the Keychain items named "maskguard session values".

## Limits

Detectors can miss values. maskguard reduces exposure; it is not a compliance guarantee.

## Contact

Questions: open an issue at github.com/niiutaa/maskguard (never include real personal data), or write to the address in COMMERCIAL.md.
