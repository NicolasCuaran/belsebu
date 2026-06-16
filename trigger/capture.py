"""Helper de screenshot independiente — invocado desde AHK con la ruta como argv[1].

Mantenido como script standalone (no usa el package belsebu) para arrancar rápido sin
importar todo el coordinator (FastAPI, Whisper, etc.). El equivalente del package
(``belsebu/capture/screen.py``) es para uso intra-coordinator.
"""

from __future__ import annotations

import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) < 2:
        print("uso: capture.py <out_png>", file=sys.stderr)
        return 2
    out = Path(sys.argv[1])
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        import mss
        import mss.tools
        with mss.mss() as sct:
            mon = sct.monitors[0]  # combined monitors
            img = sct.grab(mon)
            mss.tools.to_png(img.rgb, img.size, output=str(out))
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"screenshot failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
