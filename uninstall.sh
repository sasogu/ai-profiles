#!/usr/bin/env bash
# Desinstalador de ai-profiles. Conserva perfiles, credenciales y registro.
set -euo pipefail

BIN_DIR="${AI_PROFILES_BIN_DIR:-$HOME/.local/bin}"
LIB_DIR="${AI_PROFILES_LIB_DIR:-$HOME/.local/lib/ai-profiles}"
COMP="${XDG_DATA_HOME:-$HOME/.local/share}/bash-completion/completions/ai"
MARKER="ai-profiles"

if [[ -f "$BIN_DIR/ai" ]] && grep -q "$MARKER" "$BIN_DIR/ai"; then
    rm -f "$BIN_DIR/ai"; echo "Eliminado $BIN_DIR/ai"
fi
if [[ -f "$LIB_DIR/.$MARKER" ]]; then
    rm -rf "$LIB_DIR"; echo "Eliminado $LIB_DIR"
fi
if [[ -f "$COMP" ]] && grep -q "_ai_profiles_complete" "$COMP"; then
    rm -f "$COMP"; echo "Eliminado $COMP"
fi

echo
echo "Se conservan tus perfiles y credenciales:"
echo "  ${AI_PROFILES_DATA_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/ai-profiles}"
echo "  ${AI_PROFILES_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/ai-profiles}"
echo "Bórralos a mano solo si estás seguro: contienen las sesiones de cada cuenta."
