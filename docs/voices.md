# Belsebu — Voces TTS disponibles

## Engines

Belsebu soporta varios engines TTS configurables vía `config/belsebu.yaml → tts.engine`.

### `edge` (recomendado) — Microsoft Edge Read Aloud

**Online, gratis, sin API key, sin límite práctico.** Voces neuronales de calidad
casi humana. Latencia ~400–600 ms para frases cortas (incluye conversión mp3→wav).

Voces destacadas (`tts.edge.voice`):

| Voz | Acento | Género | Notas |
|---|---|---|---|
| `es-AR-TomasNeural` | Argentino (rioplatense) | M | Default actual. Suena natural, casual. |
| `es-AR-ElenaNeural` | Argentino (rioplatense) | F | Equivalente femenino. |
| `es-MX-JorgeNeural` | Mexicano | M | Claro, neutro. |
| `es-MX-DaliaNeural` | Mexicano | F | Muy natural. |
| `es-ES-AlvaroNeural` | Español peninsular | M | Tono profesional. |
| `es-ES-ElviraNeural` | Español peninsular | F | Estándar Madrid. |
| `es-CL-CatalinaNeural` | Chileno | F | Marcado. |
| `es-CO-GonzaloNeural` | Colombiano | M | Neutro caribeño. |

Lista completa: `.venv\Scripts\edge-tts --list-voices | findstr "es-"`.

Parámetros adicionales:
- `rate`: velocidad (`"-50%"` a `"+100%"`, default `"+15%"`)
- `volume`: volumen (`"-50%"` a `"+50%"`, default `"+0%"`)
- `pitch`: tono (`"-50Hz"` a `"+50Hz"`, default `"+0Hz"`)

### `piper` — Local, gratis, CPU

**Offline, instantáneo (~100 ms), 63 MB de modelo.** Voz más robótica que Edge
pero útil cuando no hay internet o querés latencia mínima.

Voces actuales en `voices/`:
- `es_MX-ald-medium` (Alfredo Daniel mexicano)

Voces adicionales disponibles para descargar: ver https://github.com/rhasspy/piper/blob/master/VOICES.md

Para agregar una voz Piper nueva:
```powershell
# Desde la carpeta del proyecto
.venv\Scripts\python.exe -m piper.download_voices es_ES-davefx-medium --data-dir voices
```
Después actualizá `tts.piper.voice: es_ES-davefx-medium` en `belsebu.yaml`.

## Cómo cambiar la voz

### Opción 1 — Editar belsebu.yaml manualmente

```yaml
tts:
  engine: edge
  edge:
    voice: es-AR-ElenaNeural   # cambiá acá
```

Después reiniciá el coordinador (`setup\stop.ps1` y `setup\start.ps1`) — o esperá a
que el `make_tts` factory recargue (es lazy, sólo recarga en cambio de engine).

### Opción 2 — Por voz, vía Claude

Decile a Belsebu: *"cambia la voz a Elena"* (o cualquier voz del listado).
Claude usa la action `set_config` con:
```json
{"type": "set_config", "path": "tts.edge.voice", "value": "es-AR-ElenaNeural"}
```
y el coord recarga la config automáticamente.

Si querés cambiar de engine entero (piper ↔ edge):
*"Belsebu, cambia el motor de voz a piper"* → set_config tts.engine=piper.

### Opción 3 — Tener varios shortcuts pre-armados

Editá `config/shortcuts.yaml` para agregar atajos como:
```yaml
- id: tts-elena
  match: ["us[ae] (la voz de )?elena"]
  speak: "Listo, ahora soy Elena"
  actions:
    - {type: set_config, path: "tts.edge.voice", value: "es-AR-ElenaNeural"}
```

## Comparativa rápida

| Engine | Calidad | Latencia | Offline | Costo |
|---|---|---|---|---|
| `edge` | ★★★★★ | 400–600 ms | ✗ | $0 |
| `piper` (medium) | ★★★ | 100–200 ms | ✓ | $0 |
| `xtts` (futuro) | ★★★★ | 500 ms–1 s | ✓ | $0 + 1.8GB GPU |
| `elevenlabs` (futuro) | ★★★★★+ | 400 ms | ✗ | $5+/mes |

## STT — precisión vs velocidad

El mismo trade-off existe para STT (`config/belsebu.yaml → stt.model`):

| Modelo | Tamaño | Precisión | Latencia GPU (5s audio) |
|---|---|---|---|
| `tiny` | 39 MB | ★ | ~0.3 s |
| `base` | 74 MB | ★★ | ~0.5 s |
| `small` | 244 MB | ★★★ | ~1 s |
| `medium` | 769 MB | ★★★★ | ~2 s |
| `large-v3` | 1550 MB | ★★★★★ | ~3 s |
| `large-v3-turbo` | 809 MB | ★★★★★ | ~1.5 s ← **default actual** |

Para acentos marcados (rioplatense rápido, modismos), `large-v3-turbo` da una
mejora notable de WER vs `small`. La primera vez que arranque va a descargar
~1.6 GB del cache de HuggingFace.
