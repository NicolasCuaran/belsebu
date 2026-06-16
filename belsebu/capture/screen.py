"""Screenshot capture — mss (DXGI) full-desktop PNG.

mss captura un frame completo en 16-47ms vía DirectX. Salida PNG en RGB.
"""

from __future__ import annotations

import logging
from pathlib import Path

import mss
import mss.tools

_log = logging.getLogger(__name__)


class ScreenCaptureError(RuntimeError):
    pass


def capture_screen(out_path: str | Path, monitor_index: int = 0) -> Path:
    """Captura un screenshot del monitor indicado y lo guarda como PNG.

    Args:
        out_path: ruta del PNG a generar.
        monitor_index: 0 = todos los monitores combinados, 1+ = monitor específico.

    Returns:
        Path al archivo creado.
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        with mss.mss() as sct:
            if monitor_index >= len(sct.monitors):
                raise ScreenCaptureError(
                    f"Monitor index {monitor_index} fuera de rango "
                    f"(disponibles: 0-{len(sct.monitors) - 1})"
                )
            mon = sct.monitors[monitor_index]
            img = sct.grab(mon)
            mss.tools.to_png(img.rgb, img.size, output=str(out_path))
    except Exception as exc:  # noqa: BLE001
        raise ScreenCaptureError(f"Screenshot failed: {exc}") from exc

    if not out_path.exists() or out_path.stat().st_size < 1024:
        raise ScreenCaptureError(f"PNG too small or missing: {out_path}")

    _log.info("Captured screen %s (%d bytes)", out_path.name, out_path.stat().st_size)
    return out_path


def list_monitors() -> list[dict]:
    """Devuelve la lista de monitores detectados con sus dimensiones."""
    with mss.mss() as sct:
        return list(sct.monitors)
