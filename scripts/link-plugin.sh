#!/usr/bin/env bash
# Symlinks hermes-plugins/jarvis into ~/.hermes/plugins/jarvis so Hermes
# discovers it on startup, and reminds you that `shared` needs to be on
# the same Python's path Hermes runs with. See docs/architecture.md.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLUGIN_SRC="$REPO_ROOT/hermes-plugins/jarvis"
PLUGIN_DEST="$HOME/.hermes/plugins/jarvis"

mkdir -p "$HOME/.hermes/plugins"

if [ -e "$PLUGIN_DEST" ] && [ ! -L "$PLUGIN_DEST" ]; then
  echo "error: $PLUGIN_DEST already exists and isn't a symlink — remove it first if you want to replace it." >&2
  exit 1
fi

ln -sfn "$PLUGIN_SRC" "$PLUGIN_DEST"
echo "Linked $PLUGIN_SRC -> $PLUGIN_DEST"
echo
echo "Make sure 'shared' is importable from whatever Python environment"
echo "'hermes' runs in:"
echo "  cd $REPO_ROOT && pip install -e ."
echo
echo "Then restart hermes (or run 'hermes' fresh) and check '/plugins' shows jarvis."
