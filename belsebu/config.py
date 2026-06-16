"""Config loader — lee config/belsebu.yaml en un dict con dot-notation helpers."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

import yaml

_log = logging.getLogger(__name__)


class Config:
    """Wrapper inmutable sobre el dict cargado del YAML.

    Soporta acceso por dot-notation: ``cfg.get("tts.piper.voice")``. Si el path
    no existe, devuelve ``default`` (o ``None``).
    """

    def __init__(self, data: dict[str, Any], source_path: Path) -> None:
        self._data = data
        self.source_path = source_path

    def get(self, dotted_key: str, default: Any = None) -> Any:
        node: Any = self._data
        for part in dotted_key.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def require(self, dotted_key: str) -> Any:
        value = self.get(dotted_key, _MISSING)
        if value is _MISSING:
            raise KeyError(f"Required config key missing: {dotted_key}")
        return value

    def raw(self) -> dict[str, Any]:
        """Devuelve una copia shallow del dict subyacente (para escribir back)."""
        return dict(self._data)


_MISSING = object()


def load_config(path: str | Path = "config/belsebu.yaml") -> Config:
    """Carga belsebu.yaml. Resuelve relativo a CWD o al project root."""
    p = Path(path)
    if not p.is_absolute():
        # Si el CWD no contiene config/, buscar hacia arriba hasta encontrar el yaml
        candidate = Path.cwd() / p
        if not candidate.exists():
            # Buscar siguiendo padres del archivo actual
            here = Path(__file__).resolve().parent.parent
            candidate = here / p
        p = candidate

    if not p.exists():
        raise FileNotFoundError(f"Config not found at {p}")

    with p.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    _log.info("Loaded config from %s", p)
    return Config(data=data, source_path=p)


def save_config(cfg: Config) -> None:
    """Escribe el dict de vuelta al archivo de origen. Usado por `set_config`."""
    with cfg.source_path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(cfg.raw(), f, sort_keys=False, allow_unicode=True)
    _log.info("Saved config to %s", cfg.source_path)


def get_project_root() -> Path:
    """Devuelve la raíz del proyecto Belsebu (el directorio que contiene `belsebu/`)."""
    return Path(__file__).resolve().parent.parent


def get_runtime_dirs() -> tuple[Path, Path, Path]:
    """Devuelve (tmp_dir, logs_dir, voices_dir) relativos al project root, creándolos si faltan."""
    root = get_project_root()
    tmp = root / "tmp"
    logs = root / "logs"
    voices = root / "voices"
    for d in (tmp, logs, voices):
        d.mkdir(exist_ok=True)
    return tmp, logs, voices


def project_path(*parts: str) -> Path:
    """Join al project root. Útil para construir paths absolutos a config/, voices/, etc."""
    return get_project_root().joinpath(*parts)


# Permite cambiar el env var en deployment sin tocar código
DEFAULT_CONFIG_PATH = os.environ.get("BELSEBU_CONFIG", "config/belsebu.yaml")
