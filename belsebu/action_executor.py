"""Action executor — ejecuta las actions que Claude devuelve en su BelsebuResponse.

Cada action tiene un type y campos extra propios. El executor itera y dispatch al
handler correspondiente. Las actions ``add_shortcut``, ``edit_prompt`` y ``set_config``
permiten a Claude **modificar a Belsebu mismo** — son las que habilitan la
self-improvement loop pedida en Phase 9.

Diseño: cada handler devuelve un dict con ``ok: bool``, ``result: str``, opcional
``error: str``. Útil cuando el follow_up del response necesita el output (ej. ``read_file``).
"""

from __future__ import annotations

import logging
import subprocess
import webbrowser
from pathlib import Path
from typing import Any

import yaml

from .config import Config, project_path, save_config
from .protocol import Action

_log = logging.getLogger(__name__)


class ActionError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------


def _h_shell(action: Action, _cfg: Config) -> dict[str, Any]:
    cmd = getattr(action, "command", None)
    if not cmd:
        return {"ok": False, "error": "shell action requires 'command'"}
    timeout = getattr(action, "timeout", 10) or 10
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", cmd],
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        return {
            "ok": proc.returncode == 0,
            "result": (proc.stdout or "").strip(),
            "stderr": (proc.stderr or "").strip(),
            "returncode": proc.returncode,
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"shell timeout {timeout}s"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"shell exception: {exc}"}


def _h_type_text(action: Action, cfg: Config) -> dict[str, Any]:
    text = getattr(action, "text", None)
    if text is None:
        return {"ok": False, "error": "type_text requires 'text'"}
    # Tipeo visible — el user pidió "ver cómo escribe". Default 50ms entre chars
    # (humano lento). Sobreescribible vía action.interval o cfg.actions.type_interval.
    interval = (
        getattr(action, "interval", None)
        or cfg.get("actions.type_interval", 0.05)
    )
    try:
        import pyautogui
        pyautogui.write(str(text), interval=float(interval))
        return {"ok": True, "result": f"typed {len(text)} chars at {interval}s/char"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"type_text exception: {exc}"}


def _h_mouse_move(action: Action, cfg: Config) -> dict[str, Any]:
    """Mueve el mouse a (x, y) con animación visible. duration en segundos."""
    x = getattr(action, "x", None)
    y = getattr(action, "y", None)
    if x is None or y is None:
        return {"ok": False, "error": "mouse_move requires 'x' and 'y'"}
    duration = float(getattr(action, "duration", None) or cfg.get("actions.mouse_duration", 0.4))
    try:
        import pyautogui
        pyautogui.moveTo(int(x), int(y), duration=duration)
        return {"ok": True, "result": f"moved to ({x},{y}) in {duration}s"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"mouse_move exception: {exc}"}


def _h_click(action: Action, cfg: Config) -> dict[str, Any]:
    """Click en (x, y). Si no especifica coords, clickea donde está el mouse."""
    x = getattr(action, "x", None)
    y = getattr(action, "y", None)
    button = str(getattr(action, "button", "left"))
    duration = float(getattr(action, "duration", None) or cfg.get("actions.mouse_duration", 0.4))
    try:
        import pyautogui
        if x is not None and y is not None:
            pyautogui.moveTo(int(x), int(y), duration=duration)
        pyautogui.click(button=button)
        return {"ok": True, "result": f"clicked {button} at ({x},{y})"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"click exception: {exc}"}


def _h_double_click(action: Action, cfg: Config) -> dict[str, Any]:
    x = getattr(action, "x", None)
    y = getattr(action, "y", None)
    duration = float(getattr(action, "duration", None) or cfg.get("actions.mouse_duration", 0.4))
    try:
        import pyautogui
        if x is not None and y is not None:
            pyautogui.moveTo(int(x), int(y), duration=duration)
        pyautogui.doubleClick()
        return {"ok": True, "result": f"double-clicked at ({x},{y})"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"double_click exception: {exc}"}


def _h_right_click(action: Action, cfg: Config) -> dict[str, Any]:
    x = getattr(action, "x", None)
    y = getattr(action, "y", None)
    duration = float(getattr(action, "duration", None) or cfg.get("actions.mouse_duration", 0.4))
    try:
        import pyautogui
        if x is not None and y is not None:
            pyautogui.moveTo(int(x), int(y), duration=duration)
        pyautogui.rightClick()
        return {"ok": True, "result": f"right-clicked at ({x},{y})"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"right_click exception: {exc}"}


def _h_scroll(action: Action, _cfg: Config) -> dict[str, Any]:
    """Scroll vertical. amount positivo = arriba, negativo = abajo."""
    amount = getattr(action, "amount", None)
    if amount is None:
        return {"ok": False, "error": "scroll requires 'amount' (int)"}
    try:
        import pyautogui
        pyautogui.scroll(int(amount))
        return {"ok": True, "result": f"scrolled {amount}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"scroll exception: {exc}"}


def _h_drag(action: Action, cfg: Config) -> dict[str, Any]:
    """Drag desde la posición actual a (x, y). 'duration' controla la velocidad."""
    x = getattr(action, "x", None)
    y = getattr(action, "y", None)
    if x is None or y is None:
        return {"ok": False, "error": "drag requires 'x' and 'y' (destino)"}
    duration = float(getattr(action, "duration", None) or 0.8)
    try:
        import pyautogui
        pyautogui.dragTo(int(x), int(y), duration=duration, button="left")
        return {"ok": True, "result": f"dragged to ({x},{y})"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"drag exception: {exc}"}


def _h_wait(action: Action, _cfg: Config) -> dict[str, Any]:
    """Espera N segundos. Útil entre actions cuando una UI necesita tiempo."""
    import time as _t
    seconds = float(getattr(action, "seconds", 1.0) or 1.0)
    # Cap a 10s para evitar locks accidentales
    seconds = min(seconds, 10.0)
    _t.sleep(seconds)
    return {"ok": True, "result": f"waited {seconds}s"}


# ── Acciones robustas para apps comunes ──────────────────────────────────────

def _h_spotify_search(action: Action, _cfg: Config) -> dict[str, Any]:
    """Abre Spotify en la búsqueda de ``query`` usando la URI nativa.

    Esto es MUCHO más confiable que clickear el search bar y tipear:
    - No depende de coordenadas
    - Funciona aunque Spotify no esté abierto (lo abre)
    - No requiere focus

    El user dijo "abre la canción X" → esta action lleva al resultado de búsqueda.
    Después una segunda action puede hacer Enter para reproducir el primer hit,
    o el user puede elegir manualmente.
    """
    query = getattr(action, "query", None)
    if not query:
        return {"ok": False, "error": "spotify_search requires 'query'"}
    import urllib.parse
    import subprocess as _sp
    encoded = urllib.parse.quote(str(query))
    uri = f"spotify:search:{encoded}"
    try:
        _sp.Popen(["cmd", "/c", "start", "", uri], shell=False)
        return {"ok": True, "result": f"opened spotify search: {query!r}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"spotify_search exception: {exc}"}


def _h_spotify_play_top(action: Action, _cfg: Config) -> dict[str, Any]:
    """Reproduce el primer resultado de una búsqueda en Spotify.

    Combo:
      1) Abre spotify:search:<query>
      2) Espera ~1.5s (Spotify procesa la URI)
      3) Tab + Enter para activar el primer track del listado
    """
    query = getattr(action, "query", None)
    if not query:
        return {"ok": False, "error": "spotify_play_top requires 'query'"}
    import time as _t
    import urllib.parse
    import subprocess as _sp
    encoded = urllib.parse.quote(str(query))
    try:
        _sp.Popen(["cmd", "/c", "start", "", f"spotify:search:{encoded}"], shell=False)
        _t.sleep(1.8)
        import pyautogui
        # Spotify abre la búsqueda y el primer resultado es la canción top.
        # Ctrl+Enter en Spotify reproduce el primer track del resultado.
        pyautogui.hotkey("ctrl", "enter")
        return {"ok": True, "result": f"played top result for {query!r}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"spotify_play_top exception: {exc}"}


def _h_find_image_on_screen(action: Action, _cfg: Config) -> dict[str, Any]:
    """Busca una imagen (template) en la pantalla actual y devuelve coords del centro.

    Argumentos:
      image_path: PNG/JPG del elemento a buscar (botón, ícono).
      confidence: 0.6-1.0 (default 0.85). Requiere opencv-python.
      region:    [x, y, w, h] opcional para limitar la búsqueda.

    Claude lo usa así:
      1. Pide find_image_on_screen con un template del botón
      2. Si encuentra → recibe {x, y} → emite click con esas coords
      3. Si no → recibe ok:false → busca otra estrategia
    """
    image_path = getattr(action, "image_path", None)
    if not image_path or not Path(image_path).exists():
        return {"ok": False, "error": f"find_image_on_screen: image not found: {image_path}"}
    confidence = float(getattr(action, "confidence", 0.85))
    region = getattr(action, "region", None)
    try:
        import pyautogui
        kwargs = {"confidence": confidence}
        if region and isinstance(region, list) and len(region) == 4:
            kwargs["region"] = tuple(int(v) for v in region)
        box = pyautogui.locateCenterOnScreen(str(image_path), **kwargs)
        if box is None:
            return {"ok": False, "error": "image not found on screen"}
        return {"ok": True, "result": f"found at ({box.x}, {box.y})",
                "x": int(box.x), "y": int(box.y)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"find_image_on_screen exception: {exc}"}


def _h_find_text_on_screen(action: Action, _cfg: Config) -> dict[str, Any]:
    """OCR sobre la pantalla y devuelve la bbox del texto encontrado.

    Requiere binario `tesseract` instalado en Windows. Si no lo encuentra,
    devuelve ok:false con instrucciones.
    """
    text = getattr(action, "text", None)
    if not text:
        return {"ok": False, "error": "find_text_on_screen requires 'text'"}
    try:
        import pytesseract
        from PIL import ImageGrab
        # Confirmar que tesseract está instalado
        try:
            pytesseract.get_tesseract_version()
        except pytesseract.TesseractNotFoundError:
            return {
                "ok": False,
                "error": (
                    "Tesseract no instalado. Instalalo con: winget install UB-Mannheim.TesseractOCR. "
                    "Después agregalo al PATH y reiniciá Belsebu."
                ),
            }
        screenshot = ImageGrab.grab()
        data = pytesseract.image_to_data(screenshot, output_type=pytesseract.Output.DICT,
                                         lang="spa+eng")
        needle = str(text).lower().strip()
        for i, word in enumerate(data["text"]):
            if word and needle in word.lower():
                x = data["left"][i] + data["width"][i] // 2
                y = data["top"][i] + data["height"][i] // 2
                return {"ok": True, "result": f"found {word!r} at ({x},{y})",
                        "x": x, "y": y, "matched_word": word}
        return {"ok": False, "error": f"text {text!r} no encontrado en pantalla"}
    except ImportError:
        return {"ok": False, "error": "pytesseract o PIL no instalado"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"find_text_on_screen exception: {exc}"}


def _h_switch_desktop(action: Action, _cfg: Config) -> dict[str, Any]:
    """Cambia de Virtual Desktop en Windows 11. Usa pyvda si está disponible
    (API real de Windows) para soportar GoToDesktopNumber. Fallback a hotkey
    Win+Ctrl+→/← si pyvda falla.

    direction: "right" | "left" | "next" | "prev"
    desktop_index: opcional, 0-based — usa pyvda para ir directamente.
    """
    direction = str(getattr(action, "direction", "right")).lower()
    desktop_index = getattr(action, "desktop_index", None)

    # Path 1: pyvda con índice específico
    if desktop_index is not None:
        try:
            from pyvda import VirtualDesktop, get_virtual_desktops
            desktops = get_virtual_desktops()
            idx = int(desktop_index)
            if idx < 0 or idx >= len(desktops):
                return {"ok": False, "error": f"desktop_index {idx} fuera de rango (0-{len(desktops)-1})"}
            VirtualDesktop(number=idx + 1).go()  # pyvda es 1-indexed
            import time as _t
            _t.sleep(0.4)
            return {"ok": True, "result": f"switched to desktop #{idx+1} via pyvda"}
        except Exception as exc:  # noqa: BLE001
            _log.warning("pyvda go-to-desktop falló, cayendo a hotkey: %s", exc)

    # Path 2: pyvda relativo (next/prev)
    try:
        from pyvda import VirtualDesktop
        current = VirtualDesktop.current()
        if direction in ("right", "next", "forward"):
            target = VirtualDesktop(number=current.number + 1)
        elif direction in ("left", "prev", "previous", "back"):
            target = VirtualDesktop(number=max(1, current.number - 1))
        else:
            return {"ok": False, "error": f"direction debe ser right|left, no {direction!r}"}
        target.go()
        import time as _t
        _t.sleep(0.4)
        return {"ok": True, "result": f"switched desktop {direction} via pyvda (now #{target.number})"}
    except Exception as exc:  # noqa: BLE001
        _log.warning("pyvda relative switch falló, cayendo a hotkey: %s", exc)

    # Path 3: fallback a hotkey nativa
    if direction in ("right", "next", "forward"):
        key = "right"
    elif direction in ("left", "prev", "previous", "back"):
        key = "left"
    else:
        return {"ok": False, "error": f"direction debe ser right|left, no {direction!r}"}
    try:
        import pyautogui
        pyautogui.hotkey("winleft", "ctrlleft", key)
        import time as _t
        _t.sleep(0.6)
        return {"ok": True, "result": f"switched desktop {direction} via hotkey (fallback)"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"switch_desktop exception: {exc}"}


def _h_move_window_to_desktop(action: Action, _cfg: Config) -> dict[str, Any]:
    """Mueve una ventana específica a otro desktop virtual.

    args: title_substring (str), desktop_index (0-based)

    Esto SÍ funciona con la API real de Windows (pyvda). Usado en training para
    que los notepad/chrome que abre Belsebu queden en el Desktop 2 mientras el
    user trabaja en el 1.
    """
    needle = getattr(action, "title_substring", None)
    desktop_index = getattr(action, "desktop_index", None)
    if not needle:
        return {"ok": False, "error": "move_window_to_desktop requires title_substring"}
    if desktop_index is None:
        return {"ok": False, "error": "move_window_to_desktop requires desktop_index"}
    try:
        from pyvda import AppView, VirtualDesktop, get_virtual_desktops
        desktops = get_virtual_desktops()
        idx = int(desktop_index)
        if idx < 0 or idx >= len(desktops):
            return {"ok": False, "error": f"desktop_index {idx} fuera de rango"}
        target_desktop = VirtualDesktop(number=idx + 1)
        moved = []
        for view in AppView.all():
            try:
                title = view.title or ""
            except Exception:  # noqa: BLE001
                title = ""
            if needle.lower() in title.lower():
                view.move(target_desktop)
                moved.append(title[:80])
        if not moved:
            return {"ok": False, "error": f"no windows matched {needle!r}"}
        return {"ok": True, "result": f"moved {len(moved)} window(s) to desktop #{idx+1}: {moved}"}
    except ImportError:
        return {"ok": False, "error": "pyvda no instalado"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"move_window_to_desktop exception: {exc}"}


def _h_screenshot(action: Action, _cfg: Config) -> dict[str, Any]:
    """Captura la pantalla AHORA y devuelve el path. Útil cuando Claude quiere
    ver el estado actual sin esperar al loop iter (ej. dentro de un mismo turno
    después de varias actions)."""
    from .config import get_runtime_dirs
    from .capture.screen import capture_screen, ScreenCaptureError
    out_name = getattr(action, "out_name", None)
    tmp_dir, _, _ = get_runtime_dirs()
    import time as _t
    out = tmp_dir / (out_name or f"manual_{int(_t.time() * 1000)}.png")
    try:
        capture_screen(out, monitor_index=0)
        return {"ok": True, "result": str(out), "path": str(out)}
    except ScreenCaptureError as exc:
        return {"ok": False, "error": str(exc)}


# ── Memoria persistente ──────────────────────────────────────────────────────

def _h_remember(action: Action, _cfg: Config) -> dict[str, Any]:
    """Anota un hecho en LongTermMEMORY.md para que Belsebu lo tenga presente
    en sesiones futuras. Reemplaza si el ``key`` ya existe."""
    from .memory import remember
    key = getattr(action, "key", None)
    value = getattr(action, "value", None)
    if not key:
        return {"ok": False, "error": "remember requires 'key'"}
    if not value:
        return {"ok": False, "error": "remember requires 'value'"}
    msg = remember(str(key), str(value))
    return {"ok": True, "result": msg}


def _h_forget(action: Action, _cfg: Config) -> dict[str, Any]:
    """Elimina una entrada de LongTermMEMORY.md."""
    from .memory import forget
    key = getattr(action, "key", None)
    if not key:
        return {"ok": False, "error": "forget requires 'key'"}
    msg = forget(str(key))
    return {"ok": True, "result": msg}


def _h_log_progress(action: Action, _cfg: Config) -> dict[str, Any]:
    """Anexa una línea timestamped a progress.md. Belsebu lo usa para llevar
    bitácora de lo que hizo en la sesión actual."""
    from .memory import log_progress
    text = getattr(action, "text", None)
    if not text:
        return {"ok": False, "error": "log_progress requires 'text'"}
    msg = log_progress(str(text))
    return {"ok": True, "result": msg}


# ── Orchestrator-workers (Phase B.3 + B.4) ──────────────────────────────────

def _h_spawn_worker(action: Action, cfg: Config) -> dict[str, Any]:
    """Spawnea un subprocess claude -p paralelo para una sub-tarea acotada."""
    from .orchestrator import spawn_worker
    task = getattr(action, "task", None)
    if not task:
        return {"ok": False, "error": "spawn_worker requires 'task'"}
    budget = int(getattr(action, "budget_seconds", 90) or 90)
    parent_context = getattr(action, "parent_context", None)
    return spawn_worker(cfg, str(task), budget_seconds=budget, parent_context=parent_context)


def _h_read_worker_result(action: Action, _cfg: Config) -> dict[str, Any]:
    """Lee el resultado de un worker spawneado. Bloquea hasta wait_seconds si pedís."""
    from .orchestrator import read_worker_result
    worker_id = getattr(action, "worker_id", None)
    if not worker_id:
        return {"ok": False, "error": "read_worker_result requires 'worker_id'"}
    wait = float(getattr(action, "wait_seconds", 0) or 0)
    result = read_worker_result(str(worker_id), wait_seconds=wait)
    return {"ok": True, "result": result}


def _h_list_workers(action: Action, _cfg: Config) -> dict[str, Any]:
    """Lista los workers activos / históricos."""
    from .orchestrator import list_workers
    active_only = bool(getattr(action, "active_only", False))
    workers = list_workers(active_only=active_only)
    return {"ok": True, "result": f"{len(workers)} workers", "workers": workers}


# Aliases comunes que el LLM podría usar pero pyautogui no entiende directo.
# Sin este mapeo, `pyautogui.hotkey("lwin", "r")` ignora "lwin" silenciosamente
# y manda sólo "r" — bug encontrado en bring-up real cuando Belsebu intentó
# abrir notepad con Win+R y la "r" cayó en otra ventana activa.
_HOTKEY_ALIASES = {
    "lwin": "winleft",
    "rwin": "winright",
    "windows": "winleft",
    "windowskey": "winleft",
    "win": "winleft",
    "meta": "winleft",
    "super": "winleft",
    "lctrl": "ctrlleft",
    "rctrl": "ctrlright",
    "lalt": "altleft",
    "ralt": "altright",
    "lshift": "shiftleft",
    "rshift": "shiftright",
    "esc": "escape",
    "del": "delete",
    "ins": "insert",
    "pgup": "pageup",
    "pgdn": "pagedown",
    "return": "enter",
    "pause": "pause",
    "playpause": "playpause",
    "volumeup": "volumeup",
    "volumedown": "volumedown",
    "volumemute": "volumemute",
    "nexttrack": "nexttrack",
    "prevtrack": "prevtrack",
}


def _normalize_key(k: str) -> str:
    """Normaliza alias del modelo a los nombres que entiende pyautogui."""
    lower = str(k).lower()
    return _HOTKEY_ALIASES.get(lower, lower)


def _h_hotkey(action: Action, _cfg: Config) -> dict[str, Any]:
    keys = getattr(action, "keys", None)
    if not keys or not isinstance(keys, list):
        return {"ok": False, "error": "hotkey requires 'keys' (list)"}
    try:
        import pyautogui
        normalized = [_normalize_key(k) for k in keys]
        # Validar que pyautogui conozca todas las teclas — sin esto las
        # desconocidas se ignoran silenciosamente y la combinación falla mal.
        unknown = [k for k in normalized if k not in pyautogui.KEYBOARD_KEYS]
        if unknown:
            return {
                "ok": False,
                "error": f"hotkey: teclas no reconocidas: {unknown}. Válidas: ver pyautogui.KEYBOARD_KEYS",
            }
        pyautogui.hotkey(*normalized)
        return {"ok": True, "result": f"hotkey {'+'.join(normalized)}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"hotkey exception: {exc}"}


def _h_open_url(action: Action, _cfg: Config) -> dict[str, Any]:
    url = getattr(action, "url", None)
    if not url:
        return {"ok": False, "error": "open_url requires 'url'"}
    try:
        webbrowser.open(str(url), new=2)
        return {"ok": True, "result": f"opened {url}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"open_url exception: {exc}"}


def _h_focus_window(action: Action, _cfg: Config) -> dict[str, Any]:
    needle = getattr(action, "title_substring", None)
    if not needle:
        return {"ok": False, "error": "focus_window requires 'title_substring'"}
    try:
        import pygetwindow as gw  # provided by pyautogui deps
        matches = [w for w in gw.getAllWindows() if needle.lower() in (w.title or "").lower()]
        if not matches:
            return {"ok": False, "error": f"no window matches {needle!r}"}
        matches[0].activate()
        return {"ok": True, "result": f"focused {matches[0].title!r}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"focus_window exception: {exc}"}


def _h_write_file(action: Action, _cfg: Config) -> dict[str, Any]:
    path = getattr(action, "path", None)
    content = getattr(action, "content", None)
    if not path or content is None:
        return {"ok": False, "error": "write_file requires 'path' and 'content'"}
    try:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(str(content), encoding="utf-8")
        return {"ok": True, "result": f"wrote {len(content)} chars to {p}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"write_file exception: {exc}"}


def _h_append_file(action: Action, _cfg: Config) -> dict[str, Any]:
    path = getattr(action, "path", None)
    content = getattr(action, "content", None)
    if not path or content is None:
        return {"ok": False, "error": "append_file requires 'path' and 'content'"}
    try:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(str(content))
        return {"ok": True, "result": f"appended {len(content)} chars to {p}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"append_file exception: {exc}"}


def _h_read_file(action: Action, _cfg: Config) -> dict[str, Any]:
    path = getattr(action, "path", None)
    if not path:
        return {"ok": False, "error": "read_file requires 'path'"}
    try:
        p = Path(path)
        if not p.exists():
            return {"ok": False, "error": f"file not found: {p}"}
        return {"ok": True, "result": p.read_text(encoding="utf-8")}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"read_file exception: {exc}"}


# ── Self-improvement actions: editan Belsebu mismo ───────────────────────────

def _h_add_shortcut(action: Action, _cfg: Config) -> dict[str, Any]:
    """Inserta un nuevo atajo en shortcuts.yaml."""
    shortcut_id = getattr(action, "id", None)
    match = getattr(action, "match", None)
    speak = getattr(action, "speak", "")
    actions_list = getattr(action, "actions", None)

    if not shortcut_id or not match or not isinstance(match, list):
        return {"ok": False, "error": "add_shortcut requires id, match (list), actions (list)"}
    if not actions_list or not isinstance(actions_list, list):
        return {"ok": False, "error": "add_shortcut requires actions (list)"}

    sc_path = project_path("config", "shortcuts.yaml")
    data = yaml.safe_load(sc_path.read_text(encoding="utf-8")) or {}
    shortcuts = data.setdefault("shortcuts", [])

    # Reemplazar si existe el mismo id, sino append
    existing = next((s for s in shortcuts if s.get("id") == shortcut_id), None)
    new_entry = {
        "id": shortcut_id,
        "match": match,
        "speak": speak,
        "actions": actions_list,
    }
    if existing:
        existing.clear()
        existing.update(new_entry)
        msg = f"updated shortcut '{shortcut_id}'"
    else:
        shortcuts.append(new_entry)
        msg = f"added shortcut '{shortcut_id}'"

    sc_path.write_text(
        yaml.safe_dump(data, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    return {"ok": True, "result": msg, "_reload": "shortcuts"}


def _h_edit_prompt(action: Action, _cfg: Config) -> dict[str, Any]:
    """Sobreescribe ``config/system_prompt.md``."""
    content = getattr(action, "content", None)
    if content is None:
        return {"ok": False, "error": "edit_prompt requires 'content'"}
    path = project_path("config", "system_prompt.md")
    # Backup automático del prompt anterior
    backup = path.with_suffix(".md.bak")
    if path.exists():
        backup.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    path.write_text(str(content), encoding="utf-8")
    return {"ok": True, "result": f"prompt updated ({len(content)} chars, backup at {backup.name})"}


def _h_set_config(action: Action, cfg: Config) -> dict[str, Any]:
    """Edita ``config/belsebu.yaml`` mediante dot-notation."""
    key = getattr(action, "path", None)
    value = getattr(action, "value", None)
    if not key:
        return {"ok": False, "error": "set_config requires 'path' (dot.notation)"}
    parts = key.split(".")
    node = cfg.raw()
    for p in parts[:-1]:
        if p not in node or not isinstance(node[p], dict):
            node[p] = {}
        node = node[p]
    node[parts[-1]] = value
    # Rebuild Config and save
    cfg._data = cfg.raw()  # noqa: SLF001 — controlled mutation
    save_config(cfg)
    return {"ok": True, "result": f"set {key} = {value!r}", "_reload": "config"}


def _h_claude_chat(action: Action, cfg: Config) -> dict[str, Any]:
    """Re-invoca Claude con un prompt enriquecido. Útil para multi-turn manual.

    Note: hace un new subprocess; sin historial entre invocaciones por ahora.
    """
    from .claude_runner import call_claude
    extra = getattr(action, "prompt", "")
    response = call_claude(cfg, transcript=str(extra), screen_path=None)
    return {"ok": True, "result": response.speak, "_response": response.model_dump()}


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------


_HANDLERS = {
    "shell": _h_shell,
    "type_text": _h_type_text,
    "hotkey": _h_hotkey,
    "open_url": _h_open_url,
    "focus_window": _h_focus_window,
    "mouse_move": _h_mouse_move,
    "click": _h_click,
    "double_click": _h_double_click,
    "right_click": _h_right_click,
    "scroll": _h_scroll,
    "drag": _h_drag,
    "wait": _h_wait,
    "write_file": _h_write_file,
    "append_file": _h_append_file,
    "read_file": _h_read_file,
    "add_shortcut": _h_add_shortcut,
    "edit_prompt": _h_edit_prompt,
    "set_config": _h_set_config,
    "claude_chat": _h_claude_chat,
    # Robustas
    "spotify_search": _h_spotify_search,
    "spotify_play_top": _h_spotify_play_top,
    "find_image_on_screen": _h_find_image_on_screen,
    "find_text_on_screen": _h_find_text_on_screen,
    "switch_desktop": _h_switch_desktop,
    "move_window_to_desktop": _h_move_window_to_desktop,
    "screenshot": _h_screenshot,
    # Memoria persistente
    "remember": _h_remember,
    "forget": _h_forget,
    "log_progress": _h_log_progress,
    # Multi-agent orchestrator
    "spawn_worker": _h_spawn_worker,
    "read_worker_result": _h_read_worker_result,
    "list_workers": _h_list_workers,
}


def execute(action: Action, cfg: Config) -> dict[str, Any]:
    """Ejecuta una sola action. Devuelve un dict con resultado."""
    handler = _HANDLERS.get(action.type)
    if handler is None:
        return {"ok": False, "error": f"unknown action type: {action.type}"}
    _log.info("executing action: %s", action.type)
    try:
        return handler(action, cfg)
    except Exception as exc:  # noqa: BLE001 — handlers should catch but defense in depth
        _log.exception("Action %s crashed", action.type)
        return {"ok": False, "error": f"unhandled: {exc}"}


def execute_all(actions: list[Action], cfg: Config) -> list[dict[str, Any]]:
    """Ejecuta una lista de actions en orden. Devuelve los resultados en el mismo orden."""
    return [execute(a, cfg) for a in actions]
