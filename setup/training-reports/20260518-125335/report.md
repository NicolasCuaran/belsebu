# Belsebu — Training Report

**Tasa de éxito:** 13/15 (86.7%)
**Generado:** 2026-05-18 13:00:43

## Resumen

| # | ID | PASS/FAIL | Duración | Tarea | Razón |
|---|---|---|---|---|---|
| 1 | `hour` | ✅ PASS | 19.34s | qué hora es | Belsebu respondió 'Son las 12 y 53' y la acción shell devolvió la hora del sistema 12:53, cumpliendo |
| 2 | `open-notepad` | ✅ PASS | 29.56s | abrí el bloc de notas | Una ventana de 'Sin título: Bloc de notas' (notepad.exe) está abierta y visible en pantalla. |
| 3 | `notepad-hello` | ✅ PASS | 40.3s | abrí el bloc de notas y escribí hola mundo | El Bloc de notas está abierto y muestra el texto 'hola mundo' visible en el área de edición. |
| 4 | `volume-up` | ✅ PASS | 15.08s | subí el volumen tres veces | Belsebu ejecutó tres acciones hotkey 'volumeup' con ok=True, cumpliendo el pedido de subir el volume |
| 5 | `volume-mute` | ✅ PASS | 18.8s | silenciá el audio | El agente ejecutó la hotkey 'volumemute' con ok=True y el screenshot muestra el overlay de volumen a |
| 6 | `spotify-play-paulo` | ❌ FAIL | 24.14s | reproducí Nena Maldición de Paulo Londra en Spotif | El screenshot muestra una ventana negra/vacía; no se ve Spotify con 'Nena Maldición' de Paulo Londra |
| 7 | `spotify-pause` | ✅ PASS | 22.01s | pausá la música | El agente ejecutó la acción hotkey 'playpause' con ok=True tras la transcripción 'pausá la música',  |
| 8 | `switch-desktop-right` | ✅ PASS | 14.71s | cambiá al escritorio de la derecha | Belsebu ejecutó switch_desktop direction right con ok=True, cambiando al escritorio #2 vía pyvda seg |
| 9 | `open-brave` | ✅ PASS | 19.17s | abrí el navegador | El screenshot muestra una ventana de Brave abierta y visible con la página de nueva pestaña. |
| 10 | `brave-youtube` | ❌ FAIL | 34.9s | abrí el navegador y andá a youtube | El screenshot muestra el escritorio con una terminal abierta; no hay ninguna ventana de Brave ni pes |
| 11 | `screenshot` | ✅ PASS | 40.25s | tomá una captura de pantalla | Action screenshot ok=True; archivo captura_usuario.png existe (963KB) con cabecera PNG válida (89504 |
| 12 | `files-count` | ✅ PASS | 24.22s | contame cuántos archivos hay en mi carpeta de desc | Belsebu ejecutó shell (result=48) y respondió en el speak 'Tenés 48 archivos en la carpeta de Descar |
| 13 | `paulo-info` | ✅ PASS | 15.12s | decime cuál es la nacionalidad de paulo londra | Belsebu respondió que Paulo Londra es argentino, nacido en Córdoba, cumpliendo el criterio de éxito. |
| 14 | `quijote-3-lines` | ✅ PASS | 60.67s | buscá las tres primeras líneas del Quijote y escri | El Bloc de notas está abierto con el texto inicial del Quijote ('...no quiero acordarme, no ha mucho |
| 15 | `window-list` | ✅ PASS | 50.14s | qué ventanas tengo abiertas ahora | Belsebu respondió con una lista concreta de ventanas/programas abiertos (Configuración, CMD, Belsebu |

## Detalles de fallos

### `spotify-play-paulo` — 'reproducí Nena Maldición de Paulo Londra en Spotify'
- **Razón:** El screenshot muestra una ventana negra/vacía; no se ve Spotify con 'Nena Maldición' de Paulo Londra reproduciéndose ni seleccionada, no se cumple el criterio visual.
- **Outcome:** done
- **Eventos:** 8
- **Screenshot:** `C:\Users\Ncuar\OneDrive\Desktop\Personal_Proyects\Belsebu\setup\training-reports\20260518-125335\spotify-play-paulo.png`
- **Últimos eventos:**
  - `transcript` {"text": "reproducí Nena Maldición de Paulo Londra en Spotify"}
  - `response` {"iteration": 1, "speak": "Pongo Nena Maldición de Paulo Londra", "action_count": 1, "will_loop": false}
  - `action-result` {"action_type": "spotify_play_top", "ok": true, "result": "played top result for 'Nena Maldición Paulo Londra'", "error": null}

### `brave-youtube` — 'abrí el navegador y andá a youtube'
- **Razón:** El screenshot muestra el escritorio con una terminal abierta; no hay ninguna ventana de Brave ni pestaña con youtube.com cargada.
- **Outcome:** done
- **Eventos:** 13
- **Screenshot:** `C:\Users\Ncuar\OneDrive\Desktop\Personal_Proyects\Belsebu\setup\training-reports\20260518-125335\brave-youtube.png`
- **Últimos eventos:**
  - `transcript` {"text": "abrí el navegador y andá a youtube"}
  - `response` {"iteration": 1, "speak": "Abro Brave y voy a YouTube", "action_count": 2, "will_loop": true}
  - `action-result` {"action_type": "shell", "ok": true, "result": "", "error": null}
  - `action-result` {"action_type": "wait", "ok": true, "result": "waited 3.0s", "error": null}
  - `response` {"iteration": 2, "speak": "Listo, YouTube ya está abierto", "action_count": 0, "will_loop": false}
