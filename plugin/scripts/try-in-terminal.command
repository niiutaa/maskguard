#!/bin/zsh
# Opens Claude Code with the maskguard plugin, routed through the local proxy.
# Double-click this file in Finder, or: open scripts/try-in-terminal.command
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 1
if ! curl -s -m 2 http://127.0.0.1:8787/_maskguard/health | grep -q maskguard; then
  echo "Starting the maskguard proxy..."
  scripts/maskguard start --safe | head -1 || { echo "proxy failed to start; see ~/.maskguard/proxy.log"; exit 1; }
fi
echo "maskguard proxy: http://127.0.0.1:8787   (review mode: $(sed -n 's/^mode *= *"\([a-z]*\)".*/\1/p' ~/.maskguard/config.toml | head -1))"
echo "Launching Claude Code with the maskguard plugin..."
echo
export ANTHROPIC_BASE_URL=http://127.0.0.1:8787
exec "$HOME/.local/bin/claude" --plugin-dir "$ROOT"
