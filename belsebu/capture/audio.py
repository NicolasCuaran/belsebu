"""Audio capture — ffmpeg DirectShow wrapper para Windows nativo.

El binario ffmpeg se invoca como subprocess. Default: micrófono por defecto del sistema
(via ``-i audio="default"`` no funciona en dshow → usamos ``-list_devices`` para descubrir
o config.capture.audio_device para forzar uno).

Formato fijo: PCM s16le 16 kHz mono. Es lo que faster-whisper consume nativamente.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path

from ..config import Config

_log = logging.getLogger(__name__)

# Buffer dshow chico — sin esto la latencia sube ~500ms (default es 500, queremos 50).
# Verificado en Rafael Spike B (RESEARCH.md sec 5).
_DSHOW_AUDIO_BUFFER_MS = 50


class FFmpegNotFoundError(RuntimeError):
    pass


class AudioCaptureError(RuntimeError):
    pass


def find_ffmpeg() -> str:
    """Localiza el binario ffmpeg. Busca en PATH primero, después ubicaciones conocidas."""
    found = shutil.which("ffmpeg")
    if found:
        return found

    # Winget install dir típico
    candidates = [
        r"C:\Users\Ncuar\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-8.1.1-full_build\bin\ffmpeg.exe",
        r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
    ]
    for c in candidates:
        if Path(c).exists():
            return c

    raise FFmpegNotFoundError(
        "ffmpeg no encontrado. Instalalo con: winget install Gyan.FFmpeg"
    )


def capture_audio(out_path: str | Path, cfg: Config) -> Path:
    """Graba un WAV mono 16k del micrófono y lo guarda en ``out_path``.

    Bloquea hasta que ffmpeg termina (típicamente ``audio_seconds`` segundos).
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    ffmpeg = find_ffmpeg()
    seconds = cfg.get("capture.audio_seconds", 5)
    device = cfg.get("capture.audio_device", "") or "default"
    sample_rate = cfg.get("capture.audio_sample_rate", 16000)
    channels = cfg.get("capture.audio_channels", 1)

    # Build args. dshow no acepta "default" — pero ``-i audio=default`` falla.
    # Para device por defecto del usuario, hay que poner el nombre exacto del device.
    # Si el config viene vacío, usamos ``-list_devices`` falla path: error claro al user.
    if device == "default":
        raise AudioCaptureError(
            "Hay que configurar el nombre exacto del micrófono en "
            "config/belsebu.yaml → capture.audio_device. Para ver los disponibles correr:\n"
            f'    "{ffmpeg}" -list_devices true -f dshow -i dummy'
        )

    args = [
        ffmpeg,
        "-y",
        "-f", "dshow",
        "-audio_buffer_size", str(_DSHOW_AUDIO_BUFFER_MS),
        "-i", f"audio={device}",
        "-t", str(seconds),
        "-acodec", "pcm_s16le",
        "-ar", str(sample_rate),
        "-ac", str(channels),
        str(out_path),
    ]

    _log.debug("ffmpeg args: %s", args)
    proc = subprocess.run(
        args,
        capture_output=True,
        text=True,
        timeout=seconds + 10,
    )
    if proc.returncode != 0:
        raise AudioCaptureError(
            f"ffmpeg returned {proc.returncode}: {proc.stderr[-500:]}"
        )

    if not out_path.exists() or out_path.stat().st_size < 1024:
        raise AudioCaptureError(f"ffmpeg succeeded but WAV is too small: {out_path}")

    _log.info("Captured audio %s (%d bytes)", out_path.name, out_path.stat().st_size)
    return out_path


def list_audio_devices() -> list[str]:
    """Devuelve la lista de nombres de devices dshow detectados."""
    ffmpeg = find_ffmpeg()
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
        capture_output=True,
        text=True,
    )
    # ffmpeg escribe el listado a stderr
    output = proc.stderr
    devices: list[str] = []
    in_audio_section = False
    for line in output.splitlines():
        if "DirectShow audio devices" in line:
            in_audio_section = True
            continue
        if "DirectShow video devices" in line:
            in_audio_section = False
            continue
        if in_audio_section and '"' in line:
            # formato: [dshow @ 0x...] "Mic name (Device XYZ)"
            start = line.find('"')
            end = line.rfind('"')
            if start != -1 and end > start:
                devices.append(line[start + 1 : end])
    return devices
