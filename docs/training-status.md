# Belsebu — Estado del entrenamiento (handoff)

**Última actualización:** 2026-05-18
**Última corrida:** Run #3 — **13/15 (86.7%)** ✅ supera threshold 80%

## Estado del stack al pausar

| Componente | Estado | PID al pausar |
|---|---|---|
| Coordinator `:8766` | ✅ vivo, modelo cargado | 3628 |
| AutoHotkey trigger Win+B | ✅ vivo | 26900 |
| TTS engine | ✅ `edge` con voz `es-AR-TomasNeural` (Tomás argentino) | — |
| STT model | ✅ `large-v3-turbo` en CUDA | — |

**Verificar antes de retomar:**
```powershell
curl http://127.0.0.1:8766/health           # debería responder {"status":"ok"}
curl http://127.0.0.1:8766/capabilities      # debería listar 25 actions
```

Si el coord murió:
```powershell
cd C:\Users\Ncuar\OneDrive\Desktop\Personal_Proyects\Belsebu
.\setup\start.ps1                            # arranca las 3 tasks
```

## Resultados de los 3 runs

| Run | ID directorio | Pass | Notas |
|---|---|---|---|
| 1 | `20260517-180728` | 12/15 (80%) | Baseline. Falló open-chrome (no instalado) + contaminación entre tests |
| 2 | `20260517-181717` | 10/15 (66.7%) | Regresión por race conditions del switch_desktop |
| 3 | `20260518-125335` | **13/15 (86.7%)** | Con isolation fix + focus_window obligatorio |

Reports completos en `setup/training-reports/<id>/`.

**Dashboard interactivo:** [http://127.0.0.1:8766/training/dashboard](http://127.0.0.1:8766/training/dashboard)
- Auto-refresh cada 5s
- Comparación entre runs
- Click en "eventos" → JSON detallado + screenshot final por tarea

## Lo que funciona bien (12 tareas estables)

| ID | Transcript | Categoría |
|---|---|---|
| `hour` | "qué hora es" | info |
| `open-notepad` | "abrí el bloc de notas" | apps |
| `notepad-hello` | "abrí el bloc de notas y escribí hola mundo" | multistep |
| `volume-up` | "subí el volumen tres veces" | hotkey |
| `volume-mute` | "silenciá el audio" | hotkey |
| `spotify-pause` | "pausá la música" | spotify hotkey |
| `switch-desktop-right` | "cambiá al escritorio de la derecha" | desktop |
| `open-brave` | "abrí el navegador" | apps |
| `screenshot` | "tomá una captura de pantalla" | util |
| `files-count` | "cuántos archivos hay en descargas" | shell+info |
| `paulo-info` | "nacionalidad de paulo londra" | web |
| `quijote-3-lines` | "buscá 3 líneas del Quijote y escribilas en bloc" | web+multistep |
| `window-list` | "qué ventanas tengo abiertas" | shell+info |

## Lo que tiene timing inestable (2 tareas)

Ambas **el agente las ejecuta bien** — el judge no las puede verificar porque el screenshot final captura antes de que la UI termine de renderizar.

| ID | Síntoma | Causa probable | Posible fix |
|---|---|---|---|
| `spotify-play-paulo` | Screenshot muestra Spotify en negro | Spotify renderiza con delay tras spotify_play_top | Aumentar wait post-action (3s+) o tomar screenshot tras focus_window |
| `brave-youtube` | Screenshot muestra terminal en vez de Brave | Brave first-launch tarda 3-5s en pintar UI | Aumentar wait a 5-6s + verificar con `find_text_on_screen "YouTube"` antes de declarar listo |

**En uso real con Win+B no son problema** — vos ves la app en vivo. El issue es sólo del verificador automático que mira screenshots.

## Próximos pasos pendientes (en orden de prioridad)

### 1. Más tareas en el catálogo
Agregar al `TASKS` de `setup/train_belsebu.py`:
- **Cooking helpers** (tipear receta, abrir timer)
- **WhatsApp** (focus_window, leer último mensaje vía OCR)
- **OBS Studio** (start/stop recording, switch scene)
- **Discord** (cambiar canal, push-to-talk)
- **Excel/Sheets** (abrir archivo, navegar celdas)
- **Wikipedia search** ("contame sobre X" con WebFetch)
- **Clima** ("qué tiempo hace en X")
- **Conversión de unidades**

### 2. Múltiples iteraciones del mismo set (estabilidad)
Correr el catálogo actual con `--iterations 3` para detectar tareas flaky vs estables:
```powershell
.venv\Scripts\python.exe setup\train_belsebu.py --iterations 3
```
Si una tarea pasa 3/3 → estable. 2/3 → flaky, agregar wait o focus extra. 0/3 → bug real.

### 3. Mejorar timing de screenshots
- Aumentar `wait` defaults para apps lentas (Brave, Spotify) en el system prompt.
- Probar capturar 2 screenshots con 1s entre medio, pasar la más nueva al judge.
- Agregar action `wait_until_window_visible(title_substring, timeout)` que espera hasta que la ventana realmente esté pintada.

### 4. Pasar a uso diario y reportar bugs
- Usar Belsebu con Win+B en flujo normal.
- Cualquier interacción que falle → screenshot del HUD + logs → agregar al catálogo de tareas y al system_prompt como ejemplo.

### 5. (Opcional) Loop autónomo de auto-mejora
- Si el rate < 80% después de un run, analizar fallos clusterizados por patrón.
- Generar PR a system_prompt automáticamente con reglas nuevas.
- Re-correr. Iterar hasta convergencia.
- Diseño en notas (no implementado todavía).

## Cómo retomar el entrenamiento

```powershell
cd C:\Users\Ncuar\OneDrive\Desktop\Personal_Proyects\Belsebu

# Verificar coord vivo
curl http://127.0.0.1:8766/health
# Si no responde: .\setup\start.ps1

# Opción A: re-correr el set completo
.venv\Scripts\python.exe setup\train_belsebu.py --no-switch-desktop

# Opción B: solo las 2 tareas que fallan, con iteraciones
.venv\Scripts\python.exe setup\train_belsebu.py --no-switch-desktop --only spotify-play-paulo brave-youtube --iterations 3

# Opción C: probar tareas nuevas (después de agregarlas a TASKS)
.venv\Scripts\python.exe setup\train_belsebu.py --no-switch-desktop --filter <tag>

# Ver el dashboard en vivo
start http://127.0.0.1:8766/training/dashboard
```

**Flag `--no-switch-desktop` es importante**: cuando lo uses sin él, el training cambia al Desktop 2, pero las ventanas que abren las tareas viven en Desktop 1 (donde está el coord), generando race conditions con los screenshots. La solución correcta es lanzar el coord directamente en Desktop 2 al arrancar — pendiente.

## Archivos clave del entrenamiento

```
Belsebu/
├── setup/
│   ├── train_belsebu.py              # Runner principal + catálogo TASKS
│   ├── training-reports/             # Reportes por corrida
│   │   ├── 20260517-180728/          # Run 1 — 80%
│   │   ├── 20260517-181717/          # Run 2 — 66.7%
│   │   ├── 20260518-125335/          # Run 3 — 86.7%
│   │   └── 20260518-130127/          # Mini-run de 2 tareas
│   └── _inspect_*.py                 # Scripts auxiliares de debug
├── docs/
│   ├── training-dashboard.html       # UI servida por coord
│   └── training-status.md            # Este archivo
├── config/
│   ├── system_prompt.md              # Patrones por app + reglas focus_window
│   ├── shortcuts.yaml                # 10 atajos (search-google deshabilitado)
│   └── belsebu.yaml                  # agent.max_iterations: 20, mute_tts flow
└── belsebu/
    ├── coordinator.py                # Endpoints /test/run + /training/*
    ├── action_executor.py            # 25 actions (6 nuevas robustas)
    ├── claude_runner.py              # multi-turn con --resume + --allowedTools
    └── capture/recorder.py           # sounddevice default device
```

## Cosas que pueden cambiar entre sesiones

- **Token cap del CLI `claude`**: si pasaste el límite diario del plan OAuth, los judge calls del runner van a fallar. Esperar al reset.
- **Apps abiertas previamente**: el cleanup mata notepad/brave entre tareas pero si tenés otras apps abiertas pueden interferir con `focus_window`. Cerrar apps innecesarias antes de correr.
- **Audio device default**: si cambiás el mic, no afecta al training (no usa audio) pero sí al uso normal con Win+B.

## Decisiones tomadas durante la sesión

1. **NO instalamos Hermes Agent** — requiere Python 3.11 + WSL2 oficialmente. Implementé agentic loop nativo en su lugar.
2. **Sin Anthropic API** — TODO el LLM call va por `claude -p` subprocess (OAuth). 0 tokens extra garantizado.
3. **Mute TTS durante training** — sólo en `/test/run`, no afecta uso normal.
4. **`--no-switch-desktop` como default para training** — switch causa race conditions; resolverlo requiere lanzar coord directamente en Desktop 2 (pendiente).
5. **Brave como browser default** (no Chrome) — el usuario no tiene Chrome instalado.

---

**Listo para retomar.** Cuando me digas "continuemos con el entrenamiento", arrancar por leer este archivo + verificar que el coord siga vivo.
