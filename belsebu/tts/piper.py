"""Piper TTS — local, CPU, ONNX. Por defecto voz es_MX-ald-medium.

El binario de Piper se importa por Python (``piper.voice.PiperVoice``). El modelo .onnx
+ .onnx.json viven en ``voices/``. Primera carga ~500 ms; subsiguientes <100 ms por
segundo de audio sintetizado.
"""

from __future__ import annotations

import logging
import time
import wave
from pathlib import Path

from ..config import Config, get_runtime_dirs, project_path
from .base import TTSEngine, TTSError

_log = logging.getLogger(__name__)


class PiperTTS(TTSEngine):
    name = "piper"

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.voice_name = cfg.get("tts.piper.voice", "es_MX-ald-medium")
        voice_dir = cfg.get("tts.piper.voice_dir", "voices")
        self.voice_dir = project_path(voice_dir) if not Path(voice_dir).is_absolute() else Path(voice_dir)
        self.voice_path = self.voice_dir / f"{self.voice_name}.onnx"
        self._voice = None

        if not self.voice_path.exists():
            raise TTSError(
                f"Voice ONNX no encontrada: {self.voice_path}\n"
                f"Descargala con: python -m setup.download_voice {self.voice_name}\n"
                f"O copiala desde Rafael/shared/voices/."
            )

    def _ensure_loaded(self):
        if self._voice is None:
            from piper.voice import PiperVoice  # type: ignore[import-untyped]
            _log.info("Loading Piper voice %s...", self.voice_name)
            self._voice = PiperVoice.load(str(self.voice_path), use_cuda=False)
        return self._voice

    def synthesize(self, text: str, out_path: str | Path | None = None) -> Path:
        text = text.strip()
        if not text:
            raise TTSError("texto vacío")

        if out_path is None:
            tmp_dir, _, _ = get_runtime_dirs()
            ts = int(time.time() * 1000)
            out_path = tmp_dir / f"{ts}_tts.wav"
        else:
            out_path = Path(out_path)

        voice = self._ensure_loaded()
        with wave.open(str(out_path), "wb") as wf:
            # piper-tts 1.4+: synthesize_wav setea sample_width/rate/channels automáticamente.
            # piper-tts 1.2: usaba voice.synthesize(text, wf). Si en algún momento volvemos a
            # esa versión, hay que setear manualmente: wf.setnchannels(1); wf.setsampwidth(2);
            # wf.setframerate(voice.config.sample_rate).
            voice.synthesize_wav(text, wf)

        _log.info("Piper synthesized %d chars -> %s", len(text), out_path.name)
        return out_path

    def warmup(self) -> None:
        self._ensure_loaded()
