"""Edge TTS — voces neuronales de Microsoft, gratis, sin API key.

Online (requiere conexión a internet) pero **gratis y sin límite práctico**.
Catálogo completo con `edge-tts --list-voices`. Para español sugeridos:

  es-AR-ElenaNeural    — femenino argentino (rioplatense)
  es-AR-TomasNeural    — masculino argentino (rioplatense)
  es-MX-DaliaNeural    — femenino mexicano (claro y neutro)
  es-MX-JorgeNeural    — masculino mexicano
  es-ES-AlvaroNeural   — masculino español peninsular
  es-ES-ElviraNeural   — femenino español peninsular

El módulo genera MP3 (formato nativo de edge-tts) y lo convierte a WAV con
ffmpeg para que el reproductor del HUD (winsound) lo pueda tocar. Latencia
total típica: ~400–600 ms para frases cortas (~30 chars).
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import subprocess
import time
from pathlib import Path

import edge_tts

from ..config import Config, get_runtime_dirs
from .base import TTSEngine, TTSError

_log = logging.getLogger(__name__)


def _find_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    fallback = r"C:\Users\Ncuar\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-8.1.1-full_build\bin\ffmpeg.exe"
    if Path(fallback).exists():
        return fallback
    raise TTSError("ffmpeg no encontrado — necesario para convertir mp3→wav")


class EdgeTTS(TTSEngine):
    name = "edge"

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.voice = cfg.get("tts.edge.voice", "es-AR-TomasNeural")
        # Edge usa porcentajes: "+10%" para más rápido, "-15%" para más lento
        self.rate = cfg.get("tts.edge.rate", "+15%")
        self.volume = cfg.get("tts.edge.volume", "+0%")
        # Algunos voices argentinos no aceptan rate inline — fallback "+0%"
        self.pitch = cfg.get("tts.edge.pitch", "+0Hz")
        self._ffmpeg = _find_ffmpeg()

    def synthesize(self, text: str, out_path: str | Path | None = None) -> Path:
        text = (text or "").strip()
        if not text:
            raise TTSError("texto vacío")

        if out_path is None:
            tmp_dir, _, _ = get_runtime_dirs()
            ts = int(time.time() * 1000)
            out_path = tmp_dir / f"{ts}_tts.wav"
        else:
            out_path = Path(out_path)

        mp3_path = out_path.with_suffix(".mp3")

        async def _gen() -> None:
            communicate = edge_tts.Communicate(
                text=text,
                voice=self.voice,
                rate=self.rate,
                volume=self.volume,
                pitch=self.pitch,
            )
            await communicate.save(str(mp3_path))

        try:
            asyncio.run(_gen())
        except RuntimeError as exc:
            # Algunas combinaciones de event loop (ej. dentro de FastAPI run)
            # rompen asyncio.run. Fallback: nuevo loop manual.
            if "asyncio.run() cannot be called from a running event loop" in str(exc):
                loop = asyncio.new_event_loop()
                try:
                    loop.run_until_complete(_gen())
                finally:
                    loop.close()
            else:
                raise TTSError(f"edge-tts falló: {exc}") from exc
        except Exception as exc:  # noqa: BLE001
            raise TTSError(f"edge-tts falló: {exc}") from exc

        if not mp3_path.exists() or mp3_path.stat().st_size < 256:
            raise TTSError(
                f"edge-tts no generó audio para voice={self.voice!r}. "
                f"¿Existe la voz? Probá `edge-tts --list-voices`."
            )

        # MP3 → WAV con ffmpeg (PCM s16le 22050 mono — bueno para winsound)
        proc = subprocess.run(
            [
                self._ffmpeg, "-y", "-loglevel", "error",
                "-i", str(mp3_path),
                "-acodec", "pcm_s16le", "-ar", "22050", "-ac", "1",
                str(out_path),
            ],
            capture_output=True, text=True, timeout=15,
        )
        if proc.returncode != 0:
            raise TTSError(f"ffmpeg mp3→wav falló: {proc.stderr[-200:]}")

        # Eliminar el mp3 intermedio
        try:
            mp3_path.unlink()
        except OSError:
            pass

        _log.info("Edge TTS [%s] synthesized %d chars -> %s", self.voice, len(text), out_path.name)
        return out_path

    def warmup(self) -> None:
        # Edge TTS es online — no hay modelo local que cargar. Skip.
        return None
