"""TTS factory — selecciona el engine activo según config.tts.engine.

Agregar un engine nuevo:
  1. Crear belsebu/tts/<nombre>.py con clase que herede de TTSEngine.
  2. Registrarlo en ``_REGISTRY`` con su clave.
"""

from __future__ import annotations

import logging
from typing import Callable

from ..config import Config
from .base import TTSEngine, TTSError
from .edge import EdgeTTS
from .piper import PiperTTS

_log = logging.getLogger(__name__)

_REGISTRY: dict[str, Callable[[Config], TTSEngine]] = {
    "piper": PiperTTS,
    "edge": EdgeTTS,
    # "elevenlabs": ElevenLabsTTS,  # TODO si se quiere voz premium
    # "xtts": XttsTTS,
}

_cached: TTSEngine | None = None
_cached_for_engine: str | None = None


def make_tts(cfg: Config) -> TTSEngine:
    """Devuelve el engine activo, cacheado por nombre. Recarga si la config cambió."""
    global _cached, _cached_for_engine

    engine_name = cfg.get("tts.engine", "piper")
    if _cached is not None and _cached_for_engine == engine_name:
        return _cached

    if engine_name not in _REGISTRY:
        raise TTSError(
            f"Engine TTS '{engine_name}' no registrado. Disponibles: {list(_REGISTRY)}"
        )

    _log.info("Instantiating TTS engine: %s", engine_name)
    _cached = _REGISTRY[engine_name](cfg)
    _cached_for_engine = engine_name
    return _cached


def available_engines() -> list[str]:
    return list(_REGISTRY)


def reset_cache() -> None:
    """Forzar reinstancia del engine en la próxima llamada a make_tts."""
    global _cached, _cached_for_engine
    _cached = None
    _cached_for_engine = None
