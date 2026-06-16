# Belsebu — Training Report

**Tasa de éxito:** 12/15 (80.0%)
**Generado:** 2026-05-17 18:13:16

## Resumen

| # | ID | PASS/FAIL | Duración | Tarea | Razón |
|---|---|---|---|---|---|
| 1 | `hour` | ✅ PASS | 19.57s | qué hora es | Belsebu respondió 'Son las 18 y 07' y la acción shell devolvió la hora del sistema '18:07', cumplien |
| 2 | `open-notepad` | ✅ PASS | 18.08s | abrí el bloc de notas | Ventana 'Sin título: Bloc de notas' (notepad.exe) está abierta y visible en primer plano en la panta |
| 3 | `notepad-hello` | ✅ PASS | 28.02s | abrí el bloc de notas y escribí hola mundo | El Bloc de notas está abierto y muestra el texto 'hola mundo' visible en el área de edición. |
| 4 | `volume-up` | ✅ PASS | 14.7s | subí el volumen tres veces | Belsebu ejecutó 3 veces la acción hotkey volumeup correctamente (ok=True), cumpliendo el pedido de s |
| 5 | `volume-mute` | ✅ PASS | 18.24s | silenciá el audio | Belsebu ejecutó hotkey 'volumemute' con ok=True y el overlay de volumen con icono de silencio aparec |
| 6 | `spotify-play-paulo` | ✅ PASS | 19.66s | reproducí Nena Maldición de Paulo Londra en Spotif | Spotify abierto mostrando 'Nena Maldición' de Paulo Londra como resultado principal seleccionado con |
| 7 | `spotify-pause` | ✅ PASS | 13.93s | pausá la música | Belsebu envió hotkey playpause (ok=True) tras la transcripción 'pausá la música', cumpliendo el crit |
| 8 | `switch-desktop-right` | ✅ PASS | 13.72s | cambiá al escritorio de la derecha | El agente ejecutó switch_desktop con dirección right exitosamente (ok=True, result='switched desktop |
| 9 | `open-chrome` | ❌ FAIL | 18.58s | abrí el navegador | La acción shell falló (ok=False) y el screenshot final muestra solo el explorador de archivos y una  |
| 10 | `chrome-youtube` | ❌ FAIL | 42.25s | abrí chrome y andá a youtube | El screenshot muestra solo el escritorio sin Chrome abierto; ambas acciones shell fallaron (ok=False |
| 11 | `screenshot` | ❌ FAIL | 21.47s | tomá una captura de pantalla | El agente abrió YouTube en Brave en lugar de ejecutar la action screenshot; no hay evento que devuel |
| 12 | `files-count` | ✅ PASS | 29.68s | contame cuántos archivos hay en mi carpeta de desc | Belsebu ejecutó shell (result='48') y respondió en el speak con el número: 'Tenés 48 archivos en tu  |
| 13 | `paulo-info` | ✅ PASS | 14.05s | decime cuál es la nacionalidad de paulo londra | Belsebu respondió que Paulo Londra es argentino, de Córdoba, cumpliendo el criterio de éxito. |
| 14 | `quijote-3-lines` | ✅ PASS | 37.38s | buscá las tres primeras líneas del Quijote y escri | El Bloc de notas está abierto y contiene 'En un lugar de la Mancha, de cuyo nombre no quiero acordar |
| 15 | `window-list` | ✅ PASS | 34.51s | qué ventanas tengo abiertas ahora | Belsebu ejecutó la acción y respondió con una lista de ventanas abiertas (Spotify, Configuración, Ad |

## Detalles de fallos

### `open-chrome` — 'abrí el navegador'
- **Razón:** La acción shell falló (ok=False) y el screenshot final muestra solo el explorador de archivos y una terminal, sin ninguna ventana de Chrome o Brave abierta.
- **Outcome:** done
- **Eventos:** 8
- **Screenshot:** `C:\Users\Ncuar\OneDrive\Desktop\Personal_Proyects\Belsebu\setup\training-reports\20260517-180728\open-chrome.png`
- **Últimos eventos:**
  - `transcript` {"text": "abrí el navegador"}
  - `response` {"iteration": 1, "speak": "Abro el navegador", "action_count": 1, "will_loop": false}
  - `action-result` {"action_type": "shell", "ok": false, "result": "", "error": null}

### `chrome-youtube` — 'abrí chrome y andá a youtube'
- **Razón:** El screenshot muestra solo el escritorio sin Chrome abierto; ambas acciones shell fallaron (ok=False) y YouTube nunca se cargó.
- **Outcome:** timeout
- **Eventos:** 16
- **Screenshot:** `C:\Users\Ncuar\OneDrive\Desktop\Personal_Proyects\Belsebu\setup\training-reports\20260517-180728\chrome-youtube.png`
- **Últimos eventos:**
  - `response` {"iteration": 1, "speak": "Abro Chrome en YouTube", "action_count": 2, "will_loop": true}
  - `action-result` {"action_type": "shell", "ok": false, "result": "", "error": null}
  - `action-result` {"action_type": "wait", "ok": true, "result": "waited 3.0s", "error": null}
  - `response` {"iteration": 2, "speak": "No arrancó, pruebo de otra forma", "action_count": 2, "will_loop": true}
  - `action-result` {"action_type": "shell", "ok": false, "result": "", "error": null}
  - `action-result` {"action_type": "wait", "ok": true, "result": "waited 4.0s", "error": null}

### `screenshot` — 'tomá una captura de pantalla'
- **Razón:** El agente abrió YouTube en Brave en lugar de ejecutar la action screenshot; no hay evento que devuelva un path PNG válido de una captura.
- **Outcome:** done
- **Eventos:** 4
- **Screenshot:** `C:\Users\Ncuar\OneDrive\Desktop\Personal_Proyects\Belsebu\setup\training-reports\20260517-180728\screenshot.png`
- **Últimos eventos:**
  - `response` {"iteration": 4, "speak": "Listo, abrí YouTube en Brave", "action_count": 0, "will_loop": false}
