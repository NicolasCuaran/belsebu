"""HUD overlay — tkinter floating window que muestra el stage actual.

- Top-most, sin bordes, semi-transparente.
- Invisible a screenshare / OBS / capturas via SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE).
- Subscribe al SSE /status del coordinator y actualiza el label.
- NO reproduce audio — el coordinator hace eso directo con winsound (más cerca del
  archivo, menos brincos entre procesos). El HUD solo muestra texto.
"""

from __future__ import annotations

import ctypes
import json
import logging
import threading
import time
import tkinter as tk
from ctypes import wintypes

import httpx

from ..config import Config, load_config

_log = logging.getLogger(__name__)

# WDA_EXCLUDEFROMCAPTURE = 0x11 (Win 10 2004+).
_WDA_EXCLUDEFROMCAPTURE = 0x11
_WS_EX_LAYERED = 0x00080000
_GWL_EXSTYLE = -20
_GA_ROOT = 2


def _apply_invisible_to_capture(root: tk.Tk) -> bool:
    """Aplica el affinity al HWND top-level. Devuelve True si OK."""
    try:
        root.update_idletasks()
        hwnd = root.winfo_id()
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetAncestor.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        top_hwnd = user32.GetAncestor(hwnd, _GA_ROOT) or hwnd

        # WS_EX_LAYERED requerido en algunos builds antes de SetWindowDisplayAffinity
        user32.GetWindowLongW.restype = ctypes.c_long
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.SetWindowLongW.restype = ctypes.c_long
        user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
        ex = user32.GetWindowLongW(top_hwnd, _GWL_EXSTYLE)
        user32.SetWindowLongW(top_hwnd, _GWL_EXSTYLE, ex | _WS_EX_LAYERED)

        user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
        result = user32.SetWindowDisplayAffinity(top_hwnd, _WDA_EXCLUDEFROMCAPTURE)
        _log.info("WDA_EXCLUDEFROMCAPTURE on hwnd=%s -> %s", top_hwnd, bool(result))
        return bool(result)
    except Exception as exc:  # noqa: BLE001
        _log.warning("Could not apply WDA_EXCLUDEFROMCAPTURE: %s", exc)
        return False


def _position(root: tk.Tk, anchor: str, margin: int, w: int, h: int) -> None:
    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    if "right" in anchor:
        x = sw - w - margin
    else:
        x = margin
    if "bottom" in anchor:
        y = sh - h - margin
    else:
        y = margin
    root.geometry(f"{w}x{h}+{x}+{y}")


_STAGE_TEXTS = {
    "recording-started": "🎤 Grabando · {device}",
    "recording-done": "📥 {duration_ms} ms",
    "recording-discarded": "⏭️ Descartado ({reason})",
    "received": "📥 Recibí audio",
    "transcribing": "🎙️ Escuchando...",
    "transcript": "📝 «{text}»",
    "shortcut-hit": "⚡ Atajo",
    "thinking": "🧠 Pensando...",
    "response": "💬 {speak}",
    "tts": "🔊 Hablando",
    "action-result": "🛠️ {action_type}",
    "config-reloaded": "♻️ Config recargada",
    "shortcuts-reloaded": "♻️ Atajos recargados",
    "interrupted": "✋ Interrumpido",
    "verifying": "🔍 Verificando...",
    "verification": "{verdict} · {reason}",
    "handoff-requested": "📝 Handoff (turno {turns})",
    "handoff-written": "📝 Handoff guardado",
    "progress-check": "🔬 {decision}",
    "loop-cut": "✂ Loop cortado: {decision}",
    "worker-spawned": "👥 Worker {worker_id}",
    "worker-done": "👥 ✓ {worker_id}",
    "error": "❌ {detail}",
    "done": "✓ Listo",
}


def _format_stage(event: dict) -> str:
    stage = event.get("stage", "")
    tmpl = _STAGE_TEXTS.get(stage, stage)
    try:
        return tmpl.format(**event)
    except Exception:  # noqa: BLE001
        return stage


def run_hud(config_path: str = "config/belsebu.yaml") -> int:
    cfg = load_config(config_path)
    if not cfg.get("hud.enabled", True):
        _log.info("HUD deshabilitado por config")
        return 0

    root = tk.Tk()
    root.title("Belsebu")
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    alpha = float(cfg.get("hud.background_alpha", 0.85))
    root.attributes("-alpha", alpha)

    bg_color = "#0e1116"
    fg_color = "#e6edf3"
    accent = "#7ee787"

    family = cfg.get("hud.font_family", "Segoe UI")
    size = int(cfg.get("hud.font_size", 12))
    frame = tk.Frame(root, bg=bg_color, padx=14, pady=10)
    frame.pack(fill="both", expand=True)

    title = tk.Label(frame, text="● belsebu", bg=bg_color, fg=accent,
                     font=(family, size - 1, "bold"))
    title.pack(anchor="w")

    label = tk.Label(frame, text="esperando Win+B...", bg=bg_color, fg=fg_color,
                     font=(family, size), justify="left", wraplength=420)
    label.pack(anchor="w", pady=(4, 0))

    anchor = cfg.get("hud.position", "top-right")
    margin = int(cfg.get("hud.margin", 24))
    _position(root, anchor, margin, 460, 72)

    if cfg.get("hud.invisible_to_capture", True):
        _apply_invisible_to_capture(root)

    # ── SSE subscriber ─────────────────────────────────────────────────
    coord_host = cfg.get("coordinator.host", "127.0.0.1")
    coord_port = cfg.get("coordinator.port", 8766)
    sse_url = f"http://{coord_host}:{coord_port}/status"
    stop_flag = threading.Event()

    def listen():
        backoff = 0.5
        while not stop_flag.is_set():
            try:
                with httpx.stream("GET", sse_url, timeout=None) as resp:
                    if resp.status_code != 200:
                        raise RuntimeError(f"HTTP {resp.status_code}")
                    backoff = 0.5
                    root.after(0, lambda: label.config(text="✓ conectado a coordinator"))
                    buffer = ""
                    for chunk in resp.iter_text():
                        if stop_flag.is_set():
                            return
                        buffer += chunk
                        while "\n\n" in buffer:
                            block, buffer = buffer.split("\n\n", 1)
                            data_line = next(
                                (ln[5:].strip() for ln in block.splitlines() if ln.startswith("data:")),
                                None,
                            )
                            if not data_line:
                                continue
                            try:
                                event = json.loads(data_line)
                            except json.JSONDecodeError:
                                continue
                            text = _format_stage(event)
                            if len(text) > 300:
                                text = text[:300] + "..."
                            root.after(0, lambda t=text: label.config(text=t))
            except Exception as exc:  # noqa: BLE001
                root.after(0, lambda: label.config(text=f"⌛ reconectando... ({exc.__class__.__name__})"))
                time.sleep(backoff)
                backoff = min(backoff * 2, 10.0)

    threading.Thread(target=listen, daemon=True).start()

    try:
        root.mainloop()
    except KeyboardInterrupt:
        pass
    finally:
        stop_flag.set()
    return 0
