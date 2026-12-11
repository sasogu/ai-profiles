# Changelog

## 0.1.0 — 2026-12-11

Primera versión.

- Perfiles aislados para Codex (`CODEX_HOME`), Claude Code
  (`CLAUDE_CONFIG_DIR`) y Gemini CLI (`GEMINI_CLI_HOME`), más el perfil
  `default` con la configuración actual.
- Siete perfiles iniciales (codex y claude: personal, formacion,
  caminomedio; gemini: personal).
- Órdenes `list`, `status`, `add`, `login`, `logout`, `use`, `continue`,
  `resume`, `rename`, `remove`, `doctor`, `init`, `tmux`, `skills`, `project`.
- Menú interactivo dinámico con estado de autenticación.
- Codex con credenciales en fichero por perfil; Gemini con
  `GEMINI_FORCE_FILE_STORAGE` para no compartir el llavero.
- Saneamiento del entorno y avisos por nombre de variable.
- tmux: ventanas por perfil, espacios de trabajo y detección de duplicados.
- Proyectos con detección de agentes concurrentes y worktrees de Git.
- Skills: índice `SKILLS_INDEX.json` o detección por `SKILL.md`, enlaces,
  copias adaptadas y sin sobrescrituras.
- Instalador y desinstalador idempotentes; autocompletado de Bash.
