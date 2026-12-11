# Autocompletado de Bash para «ai» (ai-profiles).
_ai_profiles_complete() {
    local cur="${COMP_WORDS[COMP_CWORD]}"
    local IFS=$'\n'
    local candidates
    candidates=$(ai __complete "$COMP_CWORD" "${COMP_WORDS[@]:1}" 2>/dev/null) || return 0
    COMPREPLY=($(compgen -W "$candidates" -- "$cur"))
}
complete -o default -F _ai_profiles_complete ai
