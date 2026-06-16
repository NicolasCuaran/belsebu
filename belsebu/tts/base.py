"""TTS engine base — abstract contract para que Belsebu use cualquier engine.

Extensible: agregar un engine = subclass de ``TTSEngine`` + registrarlo en factory.py.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path


class TTSEngine(ABC):
    """Interfaz que todo engine TTS debe cumplir."""

    name: str  # identificador corto para config.yaml

    @abstractmethod
    def synthesize(self, text: str, out_path: str | Path | None = None) -> Path:
        """Sintetiza ``text`` a un WAV y devuelve la ruta del archivo.

        Si ``out_path`` es ``None``, el engine elige una ruta en ``tmp/``.
        """
        raise NotImplementedError

    def warmup(self) -> None:
        """Pre-carga modelo / abre conexión / etc. Opcional, default no-op."""
        return None


class TTSError(RuntimeError):
    pass
