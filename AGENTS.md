# AGENTS.md — ai-profiles

- Python 3 con biblioteca estándar; sin dependencias externas.
- Pruebas: `cd tests && python3 -m unittest -v`. Usan directorios temporales,
  asistentes simulados y un socket tmux aislado; nunca tocar `~/.codex`,
  `~/.claude`, `~/.gemini` ni `~/.local/share/ai-profiles` en las pruebas.
- Tras cambiar código: ejecutar las pruebas y reinstalar con `./install.sh --no-init`.
- Nuevo asistente: módulo en `ai_profiles/providers/` + entrada en `PROVIDERS`.
- Seguridad: nada de `eval` ni `shell=True`; no mostrar valores de variables
  de autenticación; no copiar credenciales entre perfiles; no cerrar sesiones
  tmux ajenas.
- Documentación de usuario en castellano (`README.md`) y resumen en valenciano
  (`README.va.md`).
