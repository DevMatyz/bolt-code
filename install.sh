#!/usr/bin/env sh
# Installs the `bolt` command by linking it into ~/.local/bin (or $BOLT_BIN_DIR).
set -e
ROOT="$(cd "$(dirname "$0")" && pwd)"
DEST="${BOLT_BIN_DIR:-$HOME/.local/bin}"
command -v python3 >/dev/null || { echo "bolt needs python3 (3.8+)"; exit 1; }
command -v clang >/dev/null || command -v gcc >/dev/null || { echo "bolt needs clang or gcc"; exit 1; }
mkdir -p "$DEST"
ln -sf "$ROOT/bin/bolt" "$DEST/bolt"
chmod +x "$ROOT/bin/bolt"
echo "installed: $DEST/bolt"
case ":$PATH:" in *":$DEST:"*) ;; *) echo "note: add $DEST to your PATH, e.g.  export PATH=\"$DEST:\$PATH\"";; esac
