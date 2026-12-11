# AI Profiles (resum en valencià)

Gestor de perfils per a usar diverses comptes de Codex, Claude Code i Gemini
CLI amb una sola instal·lació de cada assistent. Ordre: `ai`.

- Instal·lar: `./install.sh` (sense sudo; idempotent). Desinstal·lar:
  `./uninstall.sh` (conserva perfils i credencials).
- Iniciar sessió en cada compte: `ai login claude caminomedio`, etc.
- Obrir: `ai use codex formacion`, `ai continue claude caminomedio`.
- Menú: `ai`. Estat: `ai status`. Diagnòstic: `ai doctor`.
- Espai de treball de Camino Medio en tmux: `ai tmux workspace caminomedio`.

Separar directoris evita mesclar comptes, però no protegeix entre persones
que usen el mateix usuari del sistema.

Documentació completa (en castellà): `README.md`.
