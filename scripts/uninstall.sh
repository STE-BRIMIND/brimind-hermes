#!/usr/bin/env bash
# BRIMIND edition — uninstaller.  curl -fsSL https://router.brimind.pro/uninstall.sh | bash
# Removes the pack, undoes the picker patch, keeps Hermes, your sessions and (unless --remove-key) your key.
set -euo pipefail
HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"; RMKEY=0
for a in "$@"; do case "$a" in --remove-key) RMKEY=1 ;; --hermes-home=*) HERMES_HOME="${a#*=}" ;; esac; done
export HERMES_HOME
HB=$(command -v hermes || echo "$HOME/.local/bin/hermes")
BK="$HERMES_HOME/brimind/backups/uninstall-$(date +%Y%m%d-%H%M%S)"; mkdir -p "$BK"
PY=$(ls "$HERMES_HOME"/tools/python-*/bin/python3 2>/dev/null | head -1); PY=${PY:-python3}
[ -f "$HERMES_HOME/plugins/brimind-edition/patcher.py" ] && "$PY" "$HERMES_HOME/plugins/brimind-edition/patcher.py" --undo || true
"$HB" plugins disable brimind-edition >/dev/null 2>&1 || true
for rel in plugins/model-providers/brimind plugins/brimind-edition desktop-plugins/brimind-edition desktop-plugins/bot-context-lengths; do
  [ -e "$HERMES_HOME/$rel" ] && { mkdir -p "$BK/$(dirname "$rel")"; mv "$HERMES_HOME/$rel" "$BK/$rel"; echo "removed $rel"; }
done
if [ "$RMKEY" = 1 ] && [ -f "$HERMES_HOME/.env" ]; then
  grep -v '^BRIMIND_API_KEY=' "$HERMES_HOME/.env" > "$HERMES_HOME/.env.tmp" || true; mv "$HERMES_HOME/.env.tmp" "$HERMES_HOME/.env"; chmod 600 "$HERMES_HOME/.env"; echo "key removed"
fi
if grep -q '^  provider:[[:space:]]*"\{0,1\}brimind' "$HERMES_HOME/config.yaml" 2>/dev/null; then
  echo "note: your default provider is still 'brimind' — run 'hermes model' to choose another one"
fi
echo "✓ BRIMIND edition removed (files kept in $BK). Hermes itself is untouched."
