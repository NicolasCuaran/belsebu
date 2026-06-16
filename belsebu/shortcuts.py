"""Shortcuts matcher — bypass de Claude para intents predefinidos.

Lee ``config/shortcuts.yaml``, compara el transcript del usuario contra los patterns
regex (case-insensitive) y devuelve una ``BelsebuResponse`` lista para ejecutar.

Cuando un shortcut matchea, NO se llama a Claude — esto da latencia <100ms para
intents triviales (subir volumen, abrir Spotify, etc.).

Las acciones del shortcut soportan templating ``{match_group_N}`` que se reemplaza
con los grupos capturados del regex que matcheó.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import yaml

from .config import Config, project_path
from .protocol import Action, BelsebuResponse

_log = logging.getLogger(__name__)

_TEMPLATE_RE = re.compile(r"\{match_group_(\d+)\}")


class ShortcutsRegistry:
    """Cache en memoria de shortcuts.yaml. Recarga si el archivo cambió en disco."""

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self._mtime: float | None = None
        self._entries: list[dict] = []

    @property
    def path(self) -> Path:
        p = self.cfg.get("shortcuts.file", "config/shortcuts.yaml")
        return project_path(p) if not Path(p).is_absolute() else Path(p)

    def _maybe_reload(self) -> None:
        if not self.path.exists():
            self._entries = []
            self._mtime = None
            return
        mtime = self.path.stat().st_mtime
        if self._mtime == mtime:
            return
        try:
            data = yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            _log.error("shortcuts.yaml inválido: %s", exc)
            self._entries = []
            self._mtime = mtime
            return
        self._entries = list(data.get("shortcuts", []))
        self._mtime = mtime
        _log.info("Loaded %d shortcuts from %s", len(self._entries), self.path)

    def match(self, transcript: str) -> BelsebuResponse | None:
        """Devuelve una BelsebuResponse si algún shortcut matchea, sino None."""
        if not self.cfg.get("shortcuts.enabled", True):
            return None
        self._maybe_reload()
        t = transcript.strip()
        if not t:
            return None
        for entry in self._entries:
            patterns = entry.get("match") or []
            for pat in patterns:
                try:
                    m = re.search(pat, t, re.IGNORECASE)
                except re.error as exc:
                    _log.warning("shortcut %r regex inválida (%s): %s", entry.get("id"), pat, exc)
                    continue
                if m:
                    _log.info("shortcut hit: %s (pattern %s)", entry.get("id"), pat)
                    return self._build_response(entry, m)
        return None

    def _build_response(self, entry: dict, match: re.Match) -> BelsebuResponse:
        speak = self._render(entry.get("speak", ""), match)
        actions: list[Action] = []
        for raw_action in entry.get("actions") or []:
            if not isinstance(raw_action, dict):
                continue
            rendered = {k: self._render(v, match) if isinstance(v, str) else v
                        for k, v in raw_action.items()}
            try:
                actions.append(Action(**rendered))
            except Exception as exc:  # noqa: BLE001
                _log.warning("shortcut action inválida: %s", exc)
        return BelsebuResponse(speak=speak, actions=actions, follow_up=None)

    @staticmethod
    def _render(template: Any, match: re.Match) -> Any:
        if not isinstance(template, str):
            return template

        def replace(m: re.Match) -> str:
            idx = int(m.group(1))
            try:
                return match.group(idx) or ""
            except IndexError:
                return ""

        return _TEMPLATE_RE.sub(replace, template)


# Singleton por config — instanciar una vez al startup del coordinator
_registry: ShortcutsRegistry | None = None


def get_registry(cfg: Config) -> ShortcutsRegistry:
    global _registry
    if _registry is None or _registry.cfg is not cfg:
        _registry = ShortcutsRegistry(cfg)
    return _registry
