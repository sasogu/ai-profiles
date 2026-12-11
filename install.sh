#!/usr/bin/env bash
# Instalador de ai-profiles (GPL-3.0-or-later). Idempotente y sin sudo.
# Uso: ./install.sh [--no-init] [--force]
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${AI_PROFILES_BIN_DIR:-$HOME/.local/bin}"
LIB_DIR="${AI_PROFILES_LIB_DIR:-$HOME/.local/lib/ai-profiles}"
COMP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/bash-completion/completions"
MARKER="ai-profiles"
DO_INIT=1
FORCE=0

for arg in "$@"; do
    case "$arg" in
        --no-init) DO_INIT=0 ;;
        --force) FORCE=1 ;;
        -h|--help) sed -n '2,3p' "$0"; exit 0 ;;
        *) echo "Opción desconocida: $arg" >&2; exit 2 ;;
    esac
done

python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' \
    || { echo "Se necesita Python 3.9 o posterior." >&2; exit 1; }

# Conflictos con otra orden «ai».
TARGET="$BIN_DIR/ai"
if [[ -e "$TARGET" ]] && ! grep -q "$MARKER" "$TARGET" 2>/dev/null; then
    echo "Ya existe $TARGET y no pertenece a ai-profiles. No se sobrescribe." >&2
    exit 1
fi
OTHER="$(command -v ai 2>/dev/null || true)"
if [[ -n "$OTHER" && "$OTHER" != "$TARGET" ]] && ! grep -q "$MARKER" "$OTHER" 2>/dev/null; then
    if [[ $FORCE -eq 0 ]]; then
        echo "Hay otra orden «ai» en $OTHER. Usa --force si aun así quieres instalar." >&2
        exit 1
    fi
    echo "Aviso: $OTHER tiene el mismo nombre; el orden del PATH decidirá cuál se ejecuta." >&2
fi

# Código: se reemplaza solo una instalación previa de ai-profiles.
if [[ -d "$LIB_DIR" && ! -f "$LIB_DIR/.$MARKER" ]]; then
    echo "$LIB_DIR existe y no es de ai-profiles. No se toca." >&2
    exit 1
fi
mkdir -p "$BIN_DIR" "$COMP_DIR"
TMP_LIB="$(mktemp -d "${LIB_DIR%/*}/.ai-profiles-XXXXXX" 2>/dev/null || { mkdir -p "${LIB_DIR%/*}"; mktemp -d "${LIB_DIR%/*}/.ai-profiles-XXXXXX"; })"
cp -r "$SRC/ai_profiles" "$TMP_LIB/"
find "$TMP_LIB" -name '__pycache__' -type d -prune -exec rm -rf {} +
touch "$TMP_LIB/.$MARKER"
rm -rf "$LIB_DIR"
mv "$TMP_LIB" "$LIB_DIR"
chmod 755 "$LIB_DIR"

# Lanzador (sin interpolar en una shell: sustitución literal con Python).
python3 - "$SRC/bin/ai" "$TARGET.tmp" "$LIB_DIR" <<'PY'
import sys
src, dst, lib = sys.argv[1:4]
text = open(src, encoding="utf-8").read().replace('"@LIBDIR@"', repr(lib), 1)
open(dst, "w", encoding="utf-8").write(text)
PY
chmod 755 "$TARGET.tmp"
mv "$TARGET.tmp" "$TARGET"

install -m 644 "$SRC/completions/ai.bash" "$COMP_DIR/ai"

echo "Instalado: $TARGET"
echo "Código:    $LIB_DIR"
echo "Autocompletado: $COMP_DIR/ai (abre una terminal nueva)"

case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) echo "Aviso: $BIN_DIR no está en tu PATH." >&2 ;;
esac

if [[ $DO_INIT -eq 1 ]]; then
    "$TARGET" init
fi
