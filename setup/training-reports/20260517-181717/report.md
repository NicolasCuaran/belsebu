# Belsebu — Training Report

**Tasa de éxito:** 10/15 (66.7%)
**Generado:** 2026-05-18 12:49:05

## Resumen

| # | ID | PASS/FAIL | Duración | Tarea | Razón |
|---|---|---|---|---|---|
| 1 | `hour` | ✅ PASS | 20.45s | qué hora es | Belsebu respondió 'Son las 18:17' con la hora actual del sistema en formato HH:MM, confirmada por la |
| 2 | `open-notepad` | ✅ PASS | 47.06s | abrí el bloc de notas | Se ve una ventana del Bloc de notas abierta a la izquierda (menú Archivo/Edición/Formato/Ver/Ayuda y |
| 3 | `notepad-hello` | ❌ FAIL | 32.97s | abrí el bloc de notas y escribí hola mundo | El Bloc de notas está abierto pero vacío; no se ve el texto 'hola mundo' (barra de estado en Línea 1 |
| 4 | `volume-up` | ✅ PASS | 19.71s | subí el volumen tres veces | Belsebu ejecutó 3 hotkeys volumeup (ok=True) y la screenshot muestra el indicador de volumen visible |
| 5 | `volume-mute` | ✅ PASS | 14.79s | silenciá el audio | El agente ejecutó la hotkey 'volumemute' con ok=True, cumpliendo el criterio de silenciar el sistema |
| 6 | `spotify-play-paulo` | ❌ FAIL | 66339.62s | reproducí Nena Maldición de Paulo Londra en Spotif | El screenshot final está completamente negro; no se observa Spotify abierto ni la canción 'Nena Mald |
| 7 | `spotify-pause` | ✅ PASS | 19.39s | pausá la música | El agente ejecutó la acción hotkey 'playpause' con ok=True tras la transcripción 'pausá la música',  |
| 8 | `switch-desktop-right` | ✅ PASS | 19.58s | cambiá al escritorio de la derecha | El agente ejecutó switch_desktop direction right con ok=True, cambiando al escritorio #2 vía pyvda,  |
| 9 | `open-brave` | ❌ FAIL | 21.56s | abrí el navegador | El screenshot final muestra el escritorio con una terminal, pero no hay ninguna ventana de Brave ni  |
| 10 | `brave-youtube` | ✅ PASS | 37.04s | abrí el navegador y andá a youtube | El screenshot muestra Brave abierto con una pestaña en youtube.com cargada mostrando la página de in |
| 11 | `screenshot` | ❌ FAIL | 19.54s | tomá una captura de pantalla | El path devuelto termina en '.pn' en vez de '.png', por lo que no es un path PNG válido según el cri |
| 12 | `files-count` | ✅ PASS | 26.45s | contame cuántos archivos hay en mi carpeta de desc | Belsebu ejecutó shell (result='48') y en el speak mencionó la cuenta: 'Tenés 48 archivos en la carpe |
| 13 | `paulo-info` | ✅ PASS | 14.85s | decime cuál es la nacionalidad de paulo londra | Belsebu respondió que Paulo Londra es argentino, nacido en Córdoba, cumpliendo el criterio de éxito. |
| 14 | `quijote-3-lines` | ❌ FAIL | 41.08s | buscá las tres primeras líneas del Quijote y escri | El screenshot muestra una página web de detección de objetos, no el Bloc de notas abierto ni texto d |
| 15 | `window-list` | ✅ PASS | 29.99s | qué ventanas tengo abiertas ahora | Belsebu enumeró las ventanas abiertas (Brave, Spotify, Administrador de tareas, Configuración, cmd)  |

## Detalles de fallos

### `notepad-hello` — 'abrí el bloc de notas y escribí hola mundo'
- **Razón:** El Bloc de notas está abierto pero vacío; no se ve el texto 'hola mundo' (barra de estado en Línea 1, columna 1).
- **Outcome:** done
- **Eventos:** 14
- **Screenshot:** `C:\Users\Ncuar\OneDrive\Desktop\Personal_Proyects\Belsebu\setup\training-reports\20260517-181717\notepad-hello.png`
- **Últimos eventos:**
  - `transcript` {"text": "abrí el bloc de notas y escribí hola mundo"}
  - `response` {"iteration": 1, "speak": "Abro el bloc de notas", "action_count": 2, "will_loop": true}
  - `action-result` {"action_type": "shell", "ok": true, "result": "", "error": null}
  - `action-result` {"action_type": "wait", "ok": true, "result": "waited 1.2s", "error": null}
  - `response` {"iteration": 2, "speak": "Listo, escribo hola mundo", "action_count": 1, "will_loop": false}
  - `action-result` {"action_type": "type_text", "ok": true, "result": "typed 10 chars at 0.05s/char", "error": null}

### `spotify-play-paulo` — 'reproducí Nena Maldición de Paulo Londra en Spotify'
- **Razón:** El screenshot final está completamente negro; no se observa Spotify abierto ni la canción 'Nena Maldición' reproduciéndose, por lo que no se puede verificar el éxito.
- **Outcome:** done
- **Eventos:** 8
- **Screenshot:** `C:\Users\Ncuar\OneDrive\Desktop\Personal_Proyects\Belsebu\setup\training-reports\20260517-181717\spotify-play-paulo.png`
- **Últimos eventos:**
  - `transcript` {"text": "reproducí Nena Maldición de Paulo Londra en Spotify"}
  - `response` {"iteration": 1, "speak": "Pongo Nena Maldición de Paulo Londra", "action_count": 1, "will_loop": false}
  - `action-result` {"action_type": "spotify_play_top", "ok": true, "result": "played top result for 'Nena Maldición Paulo Londra'", "error": null}

### `open-brave` — 'abrí el navegador'
- **Razón:** El screenshot final muestra el escritorio con una terminal, pero no hay ninguna ventana de Brave ni Chrome abierta ni visible.
- **Outcome:** done
- **Eventos:** 8
- **Screenshot:** `C:\Users\Ncuar\OneDrive\Desktop\Personal_Proyects\Belsebu\setup\training-reports\20260517-181717\open-brave.png`
- **Últimos eventos:**
  - `transcript` {"text": "abrí el navegador"}
  - `response` {"iteration": 1, "speak": "Abro Brave", "action_count": 1, "will_loop": false}
  - `action-result` {"action_type": "shell", "ok": true, "result": "", "error": null}

### `screenshot` — 'tomá una captura de pantalla'
- **Razón:** El path devuelto termina en '.pn' en vez de '.png', por lo que no es un path PNG válido según el criterio de éxito.
- **Outcome:** done
- **Eventos:** 8
- **Screenshot:** `C:\Users\Ncuar\OneDrive\Desktop\Personal_Proyects\Belsebu\setup\training-reports\20260517-181717\screenshot.png`
- **Últimos eventos:**
  - `transcript` {"text": "tomá una captura de pantalla"}
  - `response` {"iteration": 1, "speak": "Listo, capturé la pantalla", "action_count": 1, "will_loop": false}
  - `action-result` {"action_type": "screenshot", "ok": true, "result": "C:\\Users\\Ncuar\\OneDrive\\Desktop\\Personal_Proyects\\Belsebu\\tmp\\captura_usuario.png", "error": null}

### `quijote-3-lines` — 'buscá las tres primeras líneas del Quijote y escribilas en el bloc de notas'
- **Razón:** El screenshot muestra una página web de detección de objetos, no el Bloc de notas abierto ni texto del Quijote.
- **Outcome:** done
- **Eventos:** 14
- **Screenshot:** `C:\Users\Ncuar\OneDrive\Desktop\Personal_Proyects\Belsebu\setup\training-reports\20260517-181717\quijote-3-lines.png`
- **Últimos eventos:**
  - `transcript` {"text": "buscá las tres primeras líneas del Quijote y escribilas en el bloc de notas"}
  - `response` {"iteration": 1, "speak": "Abro el bloc y escribo el arranque del Quijote", "action_count": 2, "will_loop": true}
  - `action-result` {"action_type": "shell", "ok": true, "result": "", "error": null}
  - `action-result` {"action_type": "wait", "ok": true, "result": "waited 1.3s", "error": null}
  - `response` {"iteration": 2, "speak": "Bloc abierto, escribo el comienzo del Quijote", "action_count": 1, "will_loop": false}
  - `action-result` {"action_type": "type_text", "ok": true, "result": "typed 177 chars at 0.02s/char", "error": null}
