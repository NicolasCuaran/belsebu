# Belsebu — Training Report

**Tasa de éxito:** 0/2 (0.0%)
**Generado:** 2026-05-18 13:03:17

## Resumen

| # | ID | PASS/FAIL | Duración | Tarea | Razón |
|---|---|---|---|---|---|
| 1 | `spotify-play-paulo` | ❌ FAIL | 58.23s | reproducí Nena Maldición de Paulo Londra en Spotif | Spotify abierto pero la ventana está completamente en negro; no se ve 'Nena Maldición' ni reproducci |
| 2 | `brave-youtube` | ❌ FAIL | 52.46s | abrí el navegador y andá a youtube | judge failed: returncode=1:  |

## Detalles de fallos

### `spotify-play-paulo` — 'reproducí Nena Maldición de Paulo Londra en Spotify'
- **Razón:** Spotify abierto pero la ventana está completamente en negro; no se ve 'Nena Maldición' ni reproducción ni búsqueda.
- **Outcome:** timeout
- **Eventos:** 19
- **Screenshot:** `C:\Users\Ncuar\OneDrive\Desktop\Personal_Proyects\Belsebu\setup\training-reports\20260518-130127\spotify-play-paulo.png`
- **Últimos eventos:**
  - `action-result` {"action_type": "wait", "ok": true, "result": "waited 2.5s", "error": null}
  - `action-result` {"action_type": "focus_window", "ok": true, "result": "focused 'Spotify Premium'", "error": null}
  - `response` {"iteration": 2, "speak": "Spotify está cargando todavía, espero", "action_count": 2, "will_loop": true}
  - `action-result` {"action_type": "wait", "ok": true, "result": "waited 3.0s", "error": null}
  - `action-result` {"action_type": "focus_window", "ok": true, "result": "focused 'Spotify Premium'", "error": null}
  - `response` {"iteration": 3, "speak": "Spotify sigue en negro, le doy más tiempo y reintento la reproducción", "action_count": 4, "will_loop": true}

### `brave-youtube` — 'abrí el navegador y andá a youtube'
- **Razón:** judge failed: returncode=1: 
- **Outcome:** timeout
- **Eventos:** 4
- **Screenshot:** `C:\Users\Ncuar\OneDrive\Desktop\Personal_Proyects\Belsebu\setup\training-reports\20260518-130127\brave-youtube.png`
- **Últimos eventos:**
  - `transcript` {"text": "abrí el navegador y andá a youtube"}
