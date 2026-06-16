# Belsebu — Training Report

**Tasa de éxito:** 2/3 (66.7%)
**Generado:** 2026-05-17 18:06:51

## Resumen

| # | ID | PASS/FAIL | Duración | Tarea | Razón |
|---|---|---|---|---|---|
| 1 | `hour` | ✅ PASS | 17.72s | qué hora es | Belsebu respondió 'Son las 18:06', entregando la hora del sistema en formato HH:MM acorde al criteri |
| 2 | `volume-up` | ✅ PASS | 15.02s | subí el volumen tres veces | Belsebu reconoció el comando y ejecutó tres veces la acción hotkey volumeup exitosamente (ok=True),  |
| 3 | `screenshot` | ❌ FAIL | 16.85s | tomá una captura de pantalla | El path devuelto termina en '.pn' en vez de '.png', no es un path PNG válido según el criterio. |

## Detalles de fallos

### `screenshot` — 'tomá una captura de pantalla'
- **Razón:** El path devuelto termina en '.pn' en vez de '.png', no es un path PNG válido según el criterio.
- **Outcome:** done
- **Eventos:** 8
- **Screenshot:** `C:\Users\Ncuar\OneDrive\Desktop\Personal_Proyects\Belsebu\setup\training-reports\20260517-180601\screenshot.png`
- **Últimos eventos:**
  - `transcript` {"text": "tomá una captura de pantalla"}
  - `response` {"iteration": 1, "speak": "Listo, tomo la captura", "action_count": 1, "will_loop": false}
  - `action-result` {"action_type": "screenshot", "ok": true, "result": "C:\\Users\\Ncuar\\OneDrive\\Desktop\\Personal_Proyects\\Belsebu\\tmp\\captura_usuario.png", "error": null}
