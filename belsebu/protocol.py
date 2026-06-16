"""Protocolo de salida de Claude — schema Pydantic.

Claude responde un único JSON con este shape. Belsebu lo valida y lo ejecuta.
Si el parsing falla, hay un fallback que arma una respuesta mínima (sólo ``speak``).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


ActionType = Literal[
    # Comandos OS
    "shell",
    "type_text",
    "hotkey",
    "open_url",
    "focus_window",
    # Mouse / clicks visibles
    "mouse_move",
    "click",
    "double_click",
    "right_click",
    "scroll",
    "drag",
    # Files
    "write_file",
    "append_file",
    "read_file",
    # Loop / espera
    "wait",
    # Self-modification
    "add_shortcut",
    "edit_prompt",
    "set_config",
    # Recursión
    "claude_chat",
    # Acciones robustas para apps comunes
    "spotify_search",
    "spotify_play_top",
    "find_image_on_screen",
    "find_text_on_screen",
    "switch_desktop",
    "move_window_to_desktop",
    "screenshot",
    # Memoria persistente cross-sesión
    "remember",
    "forget",
    "log_progress",
    # Multi-agent orchestrator-workers
    "spawn_worker",
    "read_worker_result",
    "list_workers",
]


class Action(BaseModel):
    """Una acción que Belsebu ejecuta. Params libres (validados por handler concreto)."""

    type: ActionType
    # Resto de campos son flexibles — cada handler conoce su shape esperado.
    # Pydantic permite extra='allow' para no rechazar campos extra.

    model_config = {"extra": "allow"}

    def get(self, key: str, default: Any = None) -> Any:
        """Acceso uniforme a params extra (similares a un dict)."""
        return getattr(self, key, default) if hasattr(self, key) else default


_SPEAK_HARD_CAP = 2000
_NEXT_HARD_CAP = 4000


class BelsebuResponse(BaseModel):
    """Respuesta completa que Claude devuelve por turn del agentic loop.

    Si ``next`` es ``None`` el loop termina tras este turno. Si tiene contenido,
    Belsebu toma una screenshot nueva, ejecuta las actions, y vuelve a llamar a
    Claude pasándole ``next`` como prompt + screenshot fresh para que evalúe el
    progreso y decida el siguiente paso.

    Validadores son **permisivos**: si Claude excede los límites, truncamos en
    vez de rechazar todo el response. Antes (max_length estricto) un ``next``
    largo hacía caer todo el response a fallback y Belsebu no ejecutaba nada.
    """

    speak: str = Field(default="")
    actions: list[Action] = Field(default_factory=list)
    next: str | None = Field(
        default=None,
        description=(
            "Instrucción para el siguiente turno del loop agentic. None = listo, "
            "loop termina. String = Belsebu toma screenshot fresh y re-llama a "
            "Claude con esta instrucción como contexto."
        ),
    )

    # Campos internos del coord — NO los emite Claude, los inyecta Belsebu.
    session_id: str | None = Field(default=None, exclude=True)
    iteration: int = Field(default=0, exclude=True)

    @field_validator("speak", mode="before")
    @classmethod
    def _truncate_speak(cls, v: Any) -> str:
        if v is None:
            return ""
        s = str(v)
        return s if len(s) <= _SPEAK_HARD_CAP else s[: _SPEAK_HARD_CAP - 3] + "..."

    @field_validator("next", mode="before")
    @classmethod
    def _truncate_next(cls, v: Any) -> str | None:
        if v is None or v == "":
            return None
        s = str(v)
        return s if len(s) <= _NEXT_HARD_CAP else s[: _NEXT_HARD_CAP - 3] + "..."

    @classmethod
    def fallback(cls, raw_text: str) -> "BelsebuResponse":
        """Construye una respuesta degradada cuando no se pudo parsear JSON.

        Se habla el texto crudo. No se ejecutan acciones.
        """
        truncated = raw_text.strip()[:1000] if raw_text else "No pude generar una respuesta."
        return cls(speak=truncated, actions=[], next=None)
