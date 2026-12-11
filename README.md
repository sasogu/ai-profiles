# AI Profiles

Gestor de perfiles para usar **varias cuentas y sesiones simultáneas** de
OpenAI Codex CLI, Anthropic Claude Code y Google Gemini CLI con una única
instalación de cada asistente. Se usa con la orden `ai`.

Software libre (GPL-3.0-or-later). Python 3 con la biblioteca estándar, sin
dependencias externas, sin telemetría y sin llamadas de red propias.

## Cómo funciona

Cada perfil es un directorio propio dentro de `~/.local/share/ai-profiles/`
y se activa con el mecanismo oficial de cada asistente:

| Asistente   | Variable            | Directorio del perfil                                   |
|-------------|---------------------|---------------------------------------------------------|
| Codex       | `CODEX_HOME`        | `~/.local/share/ai-profiles/codex/<perfil>/`            |
| Claude Code | `CLAUDE_CONFIG_DIR` | `~/.local/share/ai-profiles/claude/<perfil>/`           |
| Gemini CLI  | `GEMINI_CLI_HOME`   | `~/.local/share/ai-profiles/gemini/<perfil>/.gemini/`   |

Cada perfil tiene sus credenciales, configuración, historial y sesiones.
El perfil **`default`** usa tu configuración actual (`~/.codex`, `~/.claude`,
`~/.gemini`) sin moverla ni copiarla.

Detalles comprobados en este equipo (Debian 13, diciembre de 2026):

- **Codex 0.175**: `CODEX_HOME` debe existir; cada perfil recibe un
  `config.toml` con `cli_auth_credentials_store = "file"` para que el token
  quede en el `auth.json` del perfil y no en el llavero del sistema. El
  demonio `app-server` se lanza por `CODEX_HOME`, así que no se comparte.
- **Claude Code 2.1**: con `CLAUDE_CONFIG_DIR` guarda `.credentials.json` y
  `.claude.json` dentro del perfil. `claude auth status` permite comprobar la
  sesión sin coste.
- **Gemini CLI 0.68**: por defecto guarda el token OAuth en el llavero con un
  nombre fijo (`gemini-cli-oauth`), común a todas las cuentas. Por eso los
  perfiles se lanzan con `GEMINI_FORCE_FILE_STORAGE=true` (opción oficial),
  que guarda el token cifrado dentro del propio perfil. Gemini no tiene orden
  de login ni de logout: `ai login` abre la CLI con su diálogo `/auth`.

Los perfiles nuevos **no heredan** la configuración de `default` (modelos,
proxies, MCP, hooks, permisos). Es intencionado: cada cuenta empieza limpia y
se configura desde el propio asistente.

## Instalación

```bash
cd ~/github/ai-profiles
./install.sh            # idempotente; sin sudo
```

Instala `~/.local/bin/ai`, el código en `~/.local/lib/ai-profiles/` y el
autocompletado de Bash en `~/.local/share/bash-completion/completions/ai`.
Crea los perfiles iniciales (`ai init`). Se niega a sobrescribir otra orden
`ai` ajena.

Desinstalar (conserva perfiles, credenciales y registro):

```bash
./uninstall.sh
```

## Primeros pasos: iniciar sesión en cada cuenta

Cada login abre el flujo oficial del asistente (navegador o código de
dispositivo). Hazlo una vez por cuenta:

```bash
ai login codex personal
ai login codex formacion
ai login codex caminomedio        # por SSH: ai login codex caminomedio --device-auth
ai login claude personal
ai login claude formacion
ai login claude caminomedio
ai login gemini personal          # elige «Login with Google» y sal con /quit
ai status                         # comprueba qué cuenta hay en cada perfil
```

`ai status` muestra el correo de la cuenta de Claude, así ves enseguida si te
has equivocado de cuenta. `ai doctor` avisa si dos perfiles tienen la misma
cuenta o credenciales idénticas.

### Perfiles con clave API

```bash
ai login codex formacion --api-key    # se pasa a «codex login --with-api-key» por stdin
ai login claude formacion --api-key   # se guarda en secrets/claude-formacion.env (600)
ai login gemini personal --api-key    # GEMINI_API_KEY en secrets/gemini-personal.env
ai logout claude formacion            # borra la clave
```

La clave se pide sin eco y nunca se escribe en el registro ni en pantalla.

## Uso

```bash
ai                                 # menú interactivo
ai list                            # asistentes y perfiles
ai use claude caminomedio          # conversación nueva en el directorio actual
ai use codex formacion --model gpt-5   # los argumentos extra pasan al asistente
ai use --cwd ~/github/educrea claude personal
ai continue claude caminomedio     # continuar la última conversación
ai resume claude caminomedio       # selector de conversaciones
ai resume codex personal ID        # recuperar una concreta
ai add claude cliente-x --label "Cliente X"
ai rename claude cliente-x cliente-y
ai remove claude cliente-y         # pide confirmación; los datos van a .papelera
ai doctor [--fix]                  # diagnóstico (--fix solo corrige permisos)
```

Equivalencias por asistente:

| Acción     | Codex                | Claude Code           | Gemini CLI               |
|------------|----------------------|-----------------------|--------------------------|
| continuar  | `codex resume --last`| `claude --continue`   | `gemini --resume latest` |
| recuperar  | `codex resume [ID]`  | `claude --resume [ID]`| `gemini --list-sessions` y `--resume N` |
| login      | `codex login`        | `claude auth login`   | diálogo `/auth`          |
| logout     | `codex logout`       | `claude auth logout`  | borra las credenciales del perfil |

Los colores se desactivan con `--no-color` o `NO_COLOR=1`. Para que el menú
no compruebe la autenticación (más rápido por SSH lento):
`AI_PROFILES_MENU_STATUS=0 ai`.

## tmux: sesiones simultáneas

```bash
ai tmux open claude caminomedio            # ventana en la sesión «ai»
ai tmux open codex formacion --project educrea --detach
ai tmux workspace caminomedio              # Codex + Claude (Camino Medio) + terminal
ai tmux list                               # paneles creados por ai
ai tmux attach                             # volver tras desconectar SSH
```

- Cada ventana se llama `asistente:perfil[@proyecto]` y cada panel muestra su
  perfil en el borde superior.
- Si ya existe la ventana o el espacio de trabajo, se reutiliza en lugar de
  duplicarlo (`--new-window` fuerza otra).
- Solo se crean sesiones con prefijo `ai`. **Nunca** se cierran ni modifican
  tus otras sesiones tmux; `ai` no tiene ninguna orden que cierre sesiones.

## Proyectos

```bash
ai project add caminomedio --path ~/github/caminomedio --provider claude --profile caminomedio
ai project add educrea --skills git-seguro,desplegar-edutictac
ai project open caminomedio                                    # usa el preferido
ai project open caminomedio --provider codex --profile caminomedio
ai project open caminomedio --tmux
ai project open educrea -- --model opus                        # args tras «--»
ai project worktree caminomedio --provider codex --profile caminomedio
ai project list | show NOMBRE | remove NOMBRE
```

Al abrir un proyecto, `ai` comprueba si ya hay otro asistente trabajando en
ese repositorio y, si lo hay, ofrece abrirlo en un **worktree de Git**
independiente (`<repo>.worktrees/<asistente>-<perfil>`, rama
`ai/<asistente>-<perfil>`). `--worktree` lo fuerza; `--no-worktree` lo omite.

## Skills compartidas

Por defecto se usa `~/ClaudeSync/skills` (o `SKILLS_REPOSITORY`, o
`ai skills repo RUTA`). Si existe `SKILLS_INDEX.json` en el repositorio se usa
como índice; si no, se detectan las carpetas con `SKILL.md`.

Formato admitido de `SKILLS_INDEX.json` (todos los campos salvo `name` son
opcionales):

```json
{"skills": [{"name": "git-seguro", "path": "git-seguro",
             "description": "…", "providers": ["claude", "codex"]}]}
```

```bash
ai skills list | search TEXTO | check
ai skills activate git-seguro --profile claude/caminomedio
ai skills activate memory-update --provider codex          # todos los perfiles de Codex
ai skills activate desplegar-edutictac --project educrea   # .claude/.agents/.gemini del repo
ai skills sync [--dry-run]
ai skills deactivate git-seguro --profile claude/caminomedio
```

- Se crea un **enlace simbólico** al repositorio cuando la skill es compatible.
- Si el `SKILL.md` necesita adaptación (falta `name` o no coincide con la
  carpeta) se hace una **copia controlada** con la marca `.ai-profiles-managed`.
- **Nunca** se sobrescribe una skill existente que no sea de ai-profiles
  (aparece como `conflicto-no-se-toca`).
- El perfil `default` no se toca salvo que lo pidas con `--profile …/default`
  (ya lo gestiona `skills-link`).
- En proyectos, las carpetas enlazadas se añaden a `.git/info/exclude` para no
  subirlas por error.
- No se comparten configuraciones MCP, credenciales ni permisos.

## Seguridad

- Directorios de perfil con permisos `700`; registro y claves con `600`.
- El registro central (`~/.config/ai-profiles/config.json`) no admite claves
  con nombres como `token`, `secret`, `password` o `api_key`.
- Al lanzar un perfil con nombre se eliminan del entorno las variables que
  podrían sustituir su cuenta (`OPENAI_API_KEY`, `CODEX_API_KEY`,
  `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_OAUTH_TOKEN`,
  `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `GOOGLE_APPLICATION_CREDENTIALS`…), las
  de otros perfiles (`CODEX_HOME`, `CLAUDE_CONFIG_DIR`, `GEMINI_CLI_HOME`) y
  las internas de una sesión de Claude Code en curso. Se avisa con el
  **nombre** de la variable, nunca con su valor.
- No se copian credenciales entre perfiles. `ai doctor` detecta credenciales
  idénticas en dos perfiles y la misma cuenta en varios perfiles.
- Se respetan las políticas de aprobación y sandbox de cada asistente: `ai`
  no añade opciones como `--dangerously-skip-permissions`.
- No se usa `eval` ni se construyen órdenes de shell: todo se ejecuta con
  listas de argumentos (`execve`, y tmux con argumentos separados).
- No hay rotación automática de cuentas para eludir límites de uso.

**Importante:** separar directorios evita *mezclar* cuentas, pero **no es un
aislamiento de seguridad** entre personas distintas que comparten la misma
cuenta del sistema operativo: cualquiera con tu usuario puede leer todos los
perfiles. Para separar personas, usa usuarios del sistema distintos.

## Comprobaciones manuales (requieren iniciar sesión)

No se automatizan porque necesitan cuentas reales y pueden consumir cuota:

1. `ai login claude caminomedio` con la cuenta de Camino Medio; luego
   `ai status` muestra ese correo solo en `claude/caminomedio`.
2. `ai login codex caminomedio`; `ai status` muestra «Logged in» solo en ese
   perfil y `~/.codex/auth.json` no cambia.
3. `ai tmux workspace caminomedio`: en el panel de Codex, `/status` muestra la
   cuenta de Camino Medio; en el de Claude, `/status` también.
4. `ai login gemini personal` y comprobar que `~/.local/share/ai-profiles/gemini/personal/.gemini/gemini-credentials.json` existe.
5. Desconectar SSH, volver a entrar y `ai tmux attach`.
6. `ai continue claude caminomedio` recupera la última conversación de esa
   cuenta y no la de `default`.

## Desarrollo

```bash
cd tests && python3 -m unittest -v
```

Las pruebas usan directorios temporales (con espacios en la ruta),
asistentes simulados y un servidor tmux aislado; no tocan tu configuración
ni hacen llamadas de red.

### Añadir un asistente

1. Crear `ai_profiles/providers/<nombre>.py` con una clase que herede de
   `Provider` (variable de perfil, órdenes de continuar/recuperar/login,
   variables de autenticación y comprobación de estado).
2. Añadirla a `PROVIDERS` en `ai_profiles/providers/__init__.py`.

El resto (menú, tmux, proyectos, skills, diagnóstico) se adapta solo.

### Estructura

```
ai_profiles/
  cli.py         interfaz de órdenes y autocompletado
  menu.py        menú interactivo
  config.py      rutas XDG y registro central
  profiles.py    perfiles y procesos en ejecución
  providers/     adaptadores (codex, claude, gemini)
  sessions.py    entorno, lanzamiento y autenticación
  projects.py    proyectos y worktrees
  skills.py      repositorio de skills
  tmux.py        integración con tmux
  security.py    permisos, entorno y ocultación de secretos
  doctor.py      estado y diagnóstico
```

## Licencia

GPL-3.0-or-later. Véase `LICENSE`.
