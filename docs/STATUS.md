# Belsebu — Estado del proyecto

## v0.1.0 — MVP funcional

### Listo

- [x] **Phase 1** — Boilerplate, config, requirements, system_prompt.md, shortcuts.yaml
- [x] **Phase 2** — Capture layer (`belsebu/capture/{audio,screen}.py`)
- [x] **Phase 3** — STT local (`belsebu/stt/transcribe.py` con CPU fallback)
- [x] **Phase 4** — TTS factory + Piper engine (`belsebu/tts/*`)
- [x] **Phase 5** — Claude runner (`belsebu/claude_runner.py`, subprocess `claude -p`, JSON parsing)
- [x] **Phase 6** — Action executor (12 action types) + Shortcuts bypass (regex matcher)
- [x] **Phase 7** — Coordinator FastAPI (`belsebu/coordinator.py`) + HUD overlay (`belsebu/hud/overlay.py`) + AHK Win+B trigger
- [x] **Phase 8** — Setup scripts (`setup/install.ps1`, `start.ps1`, `stop.ps1`, `uninstall.ps1`)

### Pendiente (Phase 9 — self-improvement)

La infraestructura está. Las actions `add_shortcut`, `edit_prompt` y `set_config` están
implementadas en `action_executor.py`. Falta:

- [ ] **Hot-reload del system_prompt** sin reiniciar el coordinator cuando `edit_prompt`
      modifica el archivo. Actualmente el runner lo lee en cada call_claude (ya está OK).
- [ ] **Comando de voz "cambia la voz a X"** — al cambiar `tts.engine`, recargar el
      factory. (Hecho parcial: action `set_config` con `_reload: config`.)
- [ ] **Nuevos engines TTS**: `belsebu/tts/edge.py` (Microsoft Edge Read Aloud, online
      gratis), `belsebu/tts/elevenlabs.py`. Registrar en `factory.py`.
- [ ] **Multi-turn**: pasar `conversation_id` a `claude_runner.call_claude` cuando
      migremos a Claude Agent SDK.

## Pendientes de testing real (todo lo de abajo se escribió sin probar live)

1. **`belsebu run`** — arranca el coordinator y bindea :8766. Verificar:
   - `/health` responde 200.
   - `/capabilities` lista los 12 actions.
   - `/status` mantiene SSE abierto.

2. **`belsebu test-tts --text "hola"`** — sintetiza con Piper, devuelve path al WAV.

3. **`belsebu test-claude --text "qué hora es"`** — invoca `claude -p`, parsea JSON.

4. **`belsebu hud`** — abre la overlay, intenta conectar a `/status`.

5. **Win+B end-to-end** — AHK lanza ffmpeg + mss, POST /trigger, coordinator transcribe,
   matchea shortcut o llama a Claude, habla por Piper.

## Setup esperado para correr Belsebu

```powershell
# Desde una PowerShell ELEVADA (admin)
cd "C:\Users\Ncuar\OneDrive\Desktop\Personal_Proyects\Belsebu"
.\setup\install.ps1
# Esto: crea venv, instala deps, copia voz desde Rafael, registra tasks,
# deshabilita Rafael's autostart.

# Después (sin admin):
.\setup\start.ps1
# Apretá Win+B y hablá.
```

## Conexión con Rafael

- Las tasks de Rafael (RafaelCoord/RafaelAHK/RafaelHUD) se **deshabilitan** durante
  `install.ps1`. No se desinstalan — se pueden reactivar con `setup/uninstall.ps1 -RestoreRafael`.
- La voz Piper `es_MX-ald-medium.onnx` se **copia** desde `Rafael/shared/voices/` si existe.
  Es la misma voz, mismo tamaño (63MB). No duplica disco si Rafael ya la tenía.
- El modelo Whisper de faster-whisper se descarga aparte al primer uso por Belsebu —
  no comparte con Rafael (vive en `~/.cache/huggingface/hub/`).

## Lecciones heredadas de Rafael (aplicadas en código)

| Pitfall | Donde se mitigó |
|---|---|
| ctranslate2 CUDA libs lazy-load → RuntimeError en inference time | `stt/transcribe.py` atrapa el RuntimeError y baja a CPU transparente |
| ffmpeg async vs coordinator (race en WAV) | `coordinator._wait_for_wav` polling de estabilidad |
| AHK autorepeat dispara cientos de triggers | `trigger/belsebu.ahk` static `lastFire` cooldown |
| WSL2 NAT IP hardcodeada se rompe en mirrored mode | Belsebu es **Windows nativo** — sin WSL, sin NAT. Default `127.0.0.1` |
| Anti-cheat blocked-gaming muteaba TTS | Belsebu no tiene gating de gaming (delegamos al user usar Win+B cuando quiera) |
| OAuth + ANTHROPIC_API_KEY billing surprise | `claude_runner.auth_check` falla si encuentra API key cuando `oauth_only=true` |
| HUD reconnecting timeout | `hud/overlay.py` tiene reconnect loop con backoff exponencial |

## Archivos clave

```
Belsebu/
├── belsebu/
│   ├── __main__.py            # CLI: run, hud, test-stt, test-tts, test-claude, version
│   ├── coordinator.py         # FastAPI :8766 — POST /trigger, GET /status SSE
│   ├── claude_runner.py       # subprocess claude -p + JSON parsing
│   ├── action_executor.py     # 12 action handlers (shell, type, hotkey, files, self-mod)
│   ├── shortcuts.py           # regex-based bypass de Claude
│   ├── protocol.py            # BelsebuResponse pydantic
│   ├── config.py              # yaml loader con dot.notation
│   ├── capture/{audio,screen}.py
│   ├── stt/transcribe.py
│   ├── tts/{base,piper,factory}.py
│   └── hud/overlay.py         # tkinter + WDA_EXCLUDEFROMCAPTURE + winsound playback
├── trigger/
│   ├── belsebu.ahk            # Win+B hotkey, ffmpeg + mss spawn, POST /trigger
│   └── capture.py             # standalone mss helper para AHK
├── config/
│   ├── belsebu.yaml           # config principal (editable por Claude vía set_config)
│   ├── shortcuts.yaml         # atajos predefinidos (editable por Claude vía add_shortcut)
│   └── system_prompt.md       # prompt principal (editable por Claude vía edit_prompt)
├── setup/
│   ├── install.ps1            # bootstrap completo (requiere admin)
│   ├── start.ps1              # arrancar las 3 tasks (no admin)
│   ├── stop.ps1               # parar
│   └── uninstall.ps1          # cleanup
├── voices/
│   └── es_MX-ald-medium.onnx  # Piper voice (copiada de Rafael o bajada)
├── tmp/                       # WAVs entrada/salida, PNGs
├── logs/                      # ahk.log, etc.
└── docs/
    ├── STATUS.md              # este archivo
    └── architecture.html      # diagrama detallado (pendiente)
```
