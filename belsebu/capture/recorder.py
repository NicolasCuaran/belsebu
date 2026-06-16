"""Streaming recorder — usa ``sounddevice`` (PortAudio) para grabar el micrófono
default del sistema.

Ventajas sobre ffmpeg dshow + nombre hardcoded:
  - Sin nombre fijo: usa siempre el "default input device" actual de Windows.
    Si el user cambia en Sound settings, el próximo recording lo respeta sin
    reiniciar nada.
  - Hot-swap: si desenchufás el USB del Corsair, el sistema cambia el default
    al mic interno automáticamente — el siguiente start() lo agarra.
  - Sin proceso ffmpeg: latencia 0 de spawn, sin race del header WAV al matar.

Diseño: una instancia global (singleton) que el coordinator usa. start() abre
un InputStream con callback que apila chunks; stop() los junta y escribe WAV.
"""

from __future__ import annotations

import logging
import threading
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np
import sounddevice as sd

_log = logging.getLogger(__name__)


class RecorderError(RuntimeError):
    pass


class Recorder:
    """Recorder thread-safe. Una sola sesión activa a la vez."""

    def __init__(self, samplerate: int = 16000, channels: int = 1, dtype: str = "int16") -> None:
        self.samplerate = samplerate
        self.channels = channels
        self.dtype = dtype
        self._stream: sd.InputStream | None = None
        self._frames: list[np.ndarray] = []
        self._lock = threading.Lock()
        self._recording = False
        self._start_time: float | None = None
        self._device_used: str | None = None

    @property
    def recording(self) -> bool:
        return self._recording

    def _resolve_default_input(self) -> tuple[int | None, str]:
        """Devuelve (device_index, device_name). ``None`` significa "default del sistema"."""
        try:
            info = sd.query_devices(kind="input")
            name = info.get("name", "default") if isinstance(info, dict) else "default"
            return None, name
        except Exception as exc:  # noqa: BLE001
            _log.warning("query_devices failed: %s — usando default sin nombre", exc)
            return None, "default"

    def start(self) -> dict[str, Any]:
        """Arranca grabación. Si ya estaba grabando, descarta lo anterior y empieza de nuevo
        (esto pasa si el AHK manda /record/start dos veces seguidas sin un /record/stop)."""
        with self._lock:
            if self._recording:
                self._abort_stream()
            self._frames = []
            self._start_time = time.time()

            device_idx, device_name = self._resolve_default_input()
            self._device_used = device_name

            def callback(indata, frame_count, time_info, status):  # noqa: ARG001
                if status:
                    # XRun/overflow — log pero no crashear
                    _log.debug("sd status: %s", status)
                self._frames.append(indata.copy())

            try:
                self._stream = sd.InputStream(
                    samplerate=self.samplerate,
                    channels=self.channels,
                    dtype=self.dtype,
                    callback=callback,
                    device=device_idx,
                    blocksize=0,   # 0 = let PortAudio pick smallest reasonable
                )
                self._stream.start()
            except sd.PortAudioError as exc:
                self._stream = None
                self._recording = False
                raise RecorderError(f"No se pudo abrir el mic default: {exc}") from exc

            self._recording = True
            _log.info("Recording started on device: %s", device_name)
            return {"device": device_name}

    def stop(self, out_path: str | Path) -> dict[str, Any] | None:
        """Termina la grabación y escribe WAV. Devuelve ``None`` si no estaba grabando."""
        with self._lock:
            if not self._recording:
                return None
            try:
                self._stream.stop()
                self._stream.close()
            except Exception as exc:  # noqa: BLE001
                _log.warning("stream.close() failed: %s", exc)
            self._stream = None
            self._recording = False

            duration_ms = int((time.time() - (self._start_time or time.time())) * 1000)

            if not self._frames:
                _log.warning("No audio frames captured (duration=%dms)", duration_ms)
                return {
                    "path": None,
                    "duration_ms": duration_ms,
                    "device": self._device_used,
                    "empty": True,
                }

            audio = np.concatenate(self._frames, axis=0)
            out_path = Path(out_path)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with wave.open(str(out_path), "wb") as wf:
                wf.setnchannels(self.channels)
                wf.setsampwidth(2)  # int16
                wf.setframerate(self.samplerate)
                wf.writeframes(audio.tobytes())

            _log.info(
                "Recording stopped: %s (%d ms, %d frames, %d bytes, device=%s)",
                out_path.name, duration_ms, audio.shape[0],
                out_path.stat().st_size, self._device_used,
            )
            return {
                "path": str(out_path),
                "duration_ms": duration_ms,
                "device": self._device_used,
                "empty": False,
            }

    def _abort_stream(self) -> None:
        """Mata el stream actual sin escribir WAV. Usado cuando llega un start nuevo
        encima de uno existente (rare, pero protección)."""
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:  # noqa: BLE001
                pass
            self._stream = None
        self._frames = []
        self._recording = False


# Singleton global — una sola grabación a la vez.
_recorder: Recorder | None = None
_recorder_lock = threading.Lock()


def get_recorder() -> Recorder:
    global _recorder
    with _recorder_lock:
        if _recorder is None:
            _recorder = Recorder()
        return _recorder


def list_input_devices() -> list[dict[str, Any]]:
    """Devuelve la lista de input devices disponibles. Útil para debug y para
    el HUD si queremos mostrar de qué mic está grabando."""
    out: list[dict[str, Any]] = []
    try:
        default_info = sd.query_devices(kind="input")
        default_name = default_info.get("name", "") if isinstance(default_info, dict) else ""
    except Exception:  # noqa: BLE001
        default_name = ""

    try:
        for idx, dev in enumerate(sd.query_devices()):
            if dev.get("max_input_channels", 0) > 0:
                out.append({
                    "index": idx,
                    "name": dev.get("name", ""),
                    "channels": dev.get("max_input_channels"),
                    "samplerate": dev.get("default_samplerate"),
                    "is_default": dev.get("name") == default_name,
                })
    except Exception as exc:  # noqa: BLE001
        _log.warning("list_input_devices failed: %s", exc)
    return out
