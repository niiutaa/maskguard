# maskguard connector edition (for the Claude plugin directory without Verified status)

The plugin directory refuses `command` hooks and code files from organizations without Verified status. The connector edition gets around neither rule: it ships **no code**, only JSON, Markdown and the icon. The masking runs in the **maskguard helper**, a small program the user installs on their own computer from this repository.

```
Claude Code ── mcp_tool hooks ──▶ plugin MCP server "helper" ──HTTP, 127.0.0.1 + key──▶ maskguard helper
                                  (address and key = plugin options)                    │ runs hooks/guard.py
                                                                                        ▼
                                                                       maskguard.inapp + Keychain (as today)
```

| Piece | File |
|---|---|
| Helper (stdlib, Python 3.9+) | `src/maskguard/helper.py`, launcher `scripts/maskguard-helper` |
| Plugin builder | `tools/build_connector_edition.py` → `connector-edition/` |
| Plugin README | `tools/README.connector.md` |
| Privacy notice (linked as `privacyPolicyUrl`) | `PRIVACY.md` |
| Tests | `tests/test_helper.py` (pytest), `tests/e2e_connector.py` (real Claude Code against a fake local model) |

## How it behaves

- **Same masking as the full plugin.** For every hook the helper rebuilds the hook event and runs `hooks/guard.py` on it, so prompts are stopped and masked (with the clipboard copy), tool output is masked, tool input gets real values back, replies show real values, and `/maskguard:*` commands run locally. Both editions share one local maskguard process, so if someone has both installed they get the same placeholders.
- **Fails closed.** UserPromptSubmit, PreToolUse and PostToolUse hooks have `onFailure: "block"`. If the helper isn't running, every prompt and tool is blocked.
- **Claude can't use the helper itself.** Claude Code shows plugin MCP tools to Claude too, and these tools could reveal values. The helper's PreToolUse hook denies every call Claude makes to its own tools.
- **Access control.** The helper listens on 127.0.0.1 only. It answers only requests with its key (kept by the user in the plugin's sensitive option), a loopback `Host` and no browser `Origin`. It never logs request bodies and makes no network connections.

## One plugin for Code and Chat

Claude chat loads a plugin's skills and commands and ignores its hooks (claude.com/docs/plugins/platform-support), so the same plugin installs in both:

- **Code tab and Claude Code:** the hooks mask prompts, tool output and documents automatically.
- **Chat:** the `masked-text` skill teaches Claude to keep placeholders intact. The masking itself happens on the Mac, outside the plugin, through the right-click actions (`src/maskguard/menu.py`, `filemask.py`) that `maskguard-helper setup` or `install-menu` adds.

`setup` and `install-menu` copy the program to `~/.maskguard/app`; run them again after changing the code.

## Build and test

```bash
python3 tools/build_connector_edition.py
```

```bash
~/.local/bin/claude plugin validate connector-edition --strict --profile directory
```

```bash
.venv/bin/python -m pytest -q
```

```bash
.venv/bin/python tests/e2e_connector.py
```

The end-to-end script runs the real Claude Code with a throwaway config folder against a fake model on 127.0.0.1, so nothing is sent anywhere and no login is used. It checks that the model never receives the test email or card number, that a written file gets the real value, that Claude's own call to a helper tool is refused, and that stopping the helper blocks everything.

## Try it in the app

1. Run `scripts/maskguard-helper setup`. It shows the address and key and starts the helper at login (a LaunchAgent, `dev.maskguard.helper`).
2. Disable the full maskguard plugin, so you're testing the connector alone.
3. Load the connector by running `claude --plugin-dir connector-edition` in a terminal, or add a local marketplace in the app, and enter the address and key when asked.

## Not verified yet

- The right-click actions inside the Claude app's message box (tested through macOS's Automator, not by clicking in the app).
- Installing the plugin in Claude chat, and whether hooks run in the newer combined Cowork and chat experience.
- Whether files dropped or pasted into a Code session pass through any hook.
- The directory's own scan: whether it accepts `mcp_tool` hooks and a `${user_config…}` server URL from a non-Verified organization. Save `connector-edition` as a draft in the portal to find out.
- Linux start-at-login (run `maskguard-helper serve` yourself there).
- A signed, notarized helper app. For now users run the Python launcher from the downloaded folder.
