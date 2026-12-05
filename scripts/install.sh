#!/usr/bin/env bash
# BRIMIND edition for Hermes — installer (Linux / macOS / WSL).
#   curl -fsSL https://router.brimind.pro/install.sh | bash
# Options (env or flags): BRIMIND_API_KEY=bk-...  --key bk-...  --hermes-home PATH  --no-hermes-install
#                         --version X.Y.Z  --non-interactive  --dry-run
# Idempotent: re-running upgrades the pack in place. Backs up the previous pack first.
# Never touches your other providers, sessions or memories; the key goes to $HERMES_HOME/.env only.
set -euo pipefail

BASE="${BRIMIND_DL_BASE:-https://router.brimind.pro}"
HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
KEY="${BRIMIND_API_KEY:-}"
VERSION=""
INSTALL_HERMES=1
INTERACTIVE=1
DRY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --key) KEY="$2"; shift 2 ;;
    --hermes-home) HERMES_HOME="$2"; shift 2 ;;
    --version) VERSION="$2"; shift 2 ;;
    --no-hermes-install) INSTALL_HERMES=0; shift ;;
    --non-interactive) INTERACTIVE=0; shift ;;
    --dry-run) DRY=1; shift ;;
    -h|--help) sed -n 2,7p "$0" 2>/dev/null || true; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done
export HERMES_HOME

c_gold=$'\033[33m'; c_ok=$'\033[32m'; c_err=$'\033[31m'; c_0=$'\033[0m'
say()  { printf '%s\n' "$*"; }
ok()   { printf '%s✓%s %s\n' "$c_ok" "$c_0" "$*"; }
die()  { printf '%s✗ %s%s\n' "$c_err" "$*" "$c_0" >&2; exit 1; }
run()  { if [ "$DRY" = 1 ]; then say "  [dry-run] $*"; else "$@"; fi; }

say "${c_gold}BRIMIND edition for Hermes${c_0} — https://router.brimind.pro"
say "HERMES_HOME: $HERMES_HOME"
for t in curl tar; do command -v "$t" >/dev/null || die "$t is required"; done
SHA=$(command -v sha256sum || true); [ -n "$SHA" ] || SHA="shasum -a 256"

# 1. Hermes itself
hermes_bin() {
  for c in "$(command -v hermes 2>/dev/null || true)" "$HOME/.local/bin/hermes" "$HERMES_HOME/hermes-agent/.hermes/bin/hermes"; do
    [ -n "$c" ] && [ -x "$c" ] && { echo "$c"; return 0; }
  done
  return 1
}
if ! HB=$(hermes_bin); then
  [ "$INSTALL_HERMES" = 1 ] || die "Hermes not found and --no-hermes-install given"
  say "→ Hermes not found: installing it with the official installer (hermes-agent.nousresearch.com)…"
  run bash -c "curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash -s -- --non-interactive --hermes-home '$HERMES_HOME'"
  HB=$(hermes_bin) || { [ "$DRY" = 1 ] && HB=hermes; } || die "Hermes install did not produce a hermes command"
fi
ok "Hermes: $HB"

# 2. Download + verify the pack
MAN=$(curl -fsSL --max-time 20 "$BASE/version.json") || die "cannot reach $BASE/version.json"
field() { printf '%s' "$MAN" | tr -d '\n' | sed -n "s/.*\"$1\"[[:space:]]*:[[:space:]]*\"\([^\"]*\)\".*/\1/p" | head -1; }
LATEST=$(printf '%s' "$MAN" | tr -d '\n' | sed -n 's/.*"latest"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p')
VERSION="${VERSION:-$LATEST}"
URL="$BASE/dl/brimind-hermes-$VERSION.tar.gz"
WANT=$(printf '%s' "$MAN" | tr -d '\n' | sed -n "s/.*\"brimind-hermes-$VERSION.tar.gz\"[^}]*\"sha256\"[[:space:]]*:[[:space:]]*\"\([0-9a-f]*\)\".*/\1/p")
[ -n "$WANT" ] || WANT=$(curl -fsSL --max-time 20 "$URL.sha256" 2>/dev/null | cut -d' ' -f1 || true)
TMP=$(mktemp -d "${TMPDIR:-/tmp}/brimind.XXXXXX"); trap 'rm -rf "$TMP"' EXIT
say "→ Downloading BRIMIND $VERSION…"
curl -fsSL --max-time 120 "$URL" -o "$TMP/pack.tgz" || die "download failed: $URL"
GOT=$($SHA "$TMP/pack.tgz" | cut -d' ' -f1)
[ -n "$WANT" ] && [ "$GOT" = "$WANT" ] || die "sha256 mismatch (got $GOT, expected ${WANT:-none})"
ok "sha256 $GOT"
tar -xzf "$TMP/pack.tgz" -C "$TMP"
SRC="$TMP/brimind-hermes"; [ -d "$SRC/plugins" ] || die "archive layout unexpected"

# 3. Back up the previous pack (if any), then install
BK="$HERMES_HOME/brimind/backups/install-$(date +%Y%m%d-%H%M%S)"
for rel in plugins/model-providers/brimind plugins/brimind-edition desktop-plugins/brimind-edition desktop-plugins/bot-context-lengths; do
  if [ -e "$HERMES_HOME/$rel" ]; then run mkdir -p "$BK/$(dirname "$rel")"; run cp -R "$HERMES_HOME/$rel" "$BK/$rel"; fi
done
[ -f "$HERMES_HOME/config.yaml" ] && { run mkdir -p "$BK"; run cp "$HERMES_HOME/config.yaml" "$BK/config.yaml"; }
[ -d "$BK" ] && ok "backup: $BK"
for rel in plugins/model-providers/brimind plugins/brimind-edition; do
  run mkdir -p "$HERMES_HOME/$(dirname "$rel")"; run rm -rf "$HERMES_HOME/$rel"; run cp -R "$SRC/$rel" "$HERMES_HOME/$rel"
done
for d in brimind-edition bot-context-lengths; do
  run mkdir -p "$HERMES_HOME/desktop-plugins/$d"; run cp "$SRC/desktop-plugins/$d/plugin.js" "$HERMES_HOME/desktop-plugins/$d/plugin.js"
done
ok "pack files installed"

# 4. Key (env, flag, or prompt) — stored only in $HERMES_HOME/.env
ENVF="$HERMES_HOME/.env"
HAVE=$(grep -E '^BRIMIND_API_KEY=bk-' "$ENVF" 2>/dev/null | head -1 | cut -d= -f2- || true)
if [ -z "$KEY" ] && [ -z "$HAVE" ] && [ "$INTERACTIVE" = 1 ] && [ -r /dev/tty ]; then
  say "Your BRIMIND key (bk-…): https://ai.brimind.pro/developers"
  printf 'Paste your key: ' > /dev/tty; stty -echo < /dev/tty 2>/dev/null || true
  IFS= read -r KEY < /dev/tty || true; stty echo < /dev/tty 2>/dev/null || true; printf '\n' > /dev/tty
fi
KEY=$(printf '%s' "$KEY" | tr -d '[:space:]')
if [ -n "$KEY" ]; then
  case "$KEY" in bk-*) ;; *) die "a BRIMIND key starts with bk-";; esac
  CODE=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 -H "Authorization: Bearer $KEY" https://api.brimind.pro/v1/models || true)
  [ "$CODE" = 200 ] || die "key rejected by api.brimind.pro (HTTP $CODE)"
  if [ "$DRY" = 0 ]; then
    mkdir -p "$HERMES_HOME"; touch "$ENVF"; chmod 600 "$ENVF"
    grep -v '^BRIMIND_API_KEY=' "$ENVF" > "$ENVF.tmp" || true; printf 'BRIMIND_API_KEY=%s\n' "$KEY" >> "$ENVF.tmp"; mv "$ENVF.tmp" "$ENVF"; chmod 600 "$ENVF"
  fi
  ok "key saved to $ENVF (bk-…${KEY: -4})"
elif [ -n "$HAVE" ]; then ok "key already in $ENVF (kept)"
else say "${c_gold}!${c_0} no key yet: run 'hermes model' → BRIMIND and paste it later"; fi

# 5. Enable + patch + default model (only on a fresh setup: never override a chosen model)
run "$HB" plugins enable brimind-edition >/dev/null 2>&1 || true
run "$HERMES_HOME/hermes-agent/.hermes/bin/hermes" brimind repatch >/dev/null 2>&1 || run "$HB" brimind repatch >/dev/null 2>&1 || true
CUR=$(sed -n 's/^  provider:[[:space:]]*"\{0,1\}\([^"]*\)"\{0,1\}[[:space:]]*$/\1/p' "$HERMES_HOME/config.yaml" 2>/dev/null | head -1)
if [ -n "$KEY$HAVE" ] && { [ -z "$CUR" ] || [ "$CUR" = auto ]; }; then
  run "$HB" config set model.provider brimind >/dev/null 2>&1 || true
  run "$HB" config set model.default codex:medium >/dev/null 2>&1 || true
  run "$HB" config set model.base_url https://api.brimind.pro/v1 >/dev/null 2>&1 || true
  ok "default model: BRIMIND codex:medium"
fi
[ "$DRY" = 0 ] && { "$HB" brimind status 2>/dev/null | sed 's/^/  /' || true; }
say ""
ok "BRIMIND $VERSION installed. Next: run 'hermes' (or 'hermes model' → BRIMIND). Footer shows tokens, skills router, memory router."
say "  Update: hermes brimind update · Rollback: hermes brimind rollback · Uninstall: curl -fsSL $BASE/uninstall.sh | bash"
