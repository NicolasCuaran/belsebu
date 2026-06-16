"""Belsebu — memoria persistente cross-sesión.

Dos archivos en ``.belsebu/``:

  - ``LongTermMEMORY.md`` — Hechos estables sobre el usuario, atajos
    aprendidos, correcciones a no repetir. Persiste indefinidamente.
    Compactación automática al superar ``LONG_TERM_CAP_BYTES``.

  - ``progress.md`` — Bitácora de la sesión actual: qué hizo Belsebu hoy.
    Se resetea si pasó más de ``reset_progress_after_hours`` desde el último
    write.

Ambos archivos se inyectan al system prompt en cada ``claude -p``, así Claude
arranca cada turno con contexto cross-sesión sin tener que re-aprender nada.

API pública (usada por claude_runner y action_executor):

    load_memory_block() → str   # bloque markdown listo para inyectar
    remember(key, value)        # agrega entrada estable
    forget(key)                 # elimina entrada
    log_progress(text)          # anexa a progress.md
    maybe_reset_progress()      # llamado al startup, decide si resetear
"""

from __future__ import annotations

import logging
import re
import time
from pathlib import Path

from .config import get_project_root, load_config

_log = logging.getLogger(__name__)

LONG_TERM_CAP_BYTES = 8192
PROGRESS_MAX_LINES = 60  # truncamos las más viejas si supera esto

_state_dir = get_project_root() / ".belsebu"
_long_term_path = _state_dir / "LongTermMEMORY.md"
_progress_path = _state_dir / "progress.md"


def _ensure_paths() -> None:
    _state_dir.mkdir(exist_ok=True)
    (_state_dir / "handoffs").mkdir(exist_ok=True)
    if not _long_term_path.exists():
        _long_term_path.write_text(
            "# Belsebu — Memoria de largo plazo\n\n_(vacía — Belsebu la va a llenar con `remember`)_\n",
            encoding="utf-8",
        )
    if not _progress_path.exists():
        _progress_path.write_text(
            "# Belsebu — Progreso de sesión actual\n\n", encoding="utf-8"
        )


# ---------------------------------------------------------------------------
# Lectura para inyección al prompt
# ---------------------------------------------------------------------------


def load_long_term() -> str:
    _ensure_paths()
    try:
        return _long_term_path.read_text(encoding="utf-8")
    except OSError as exc:
        _log.warning("No pude leer LongTermMEMORY.md: %s", exc)
        return ""


def load_progress() -> str:
    _ensure_paths()
    try:
        return _progress_path.read_text(encoding="utf-8")
    except OSError as exc:
        _log.warning("No pude leer progress.md: %s", exc)
        return ""


def load_memory_block() -> str:
    """Devuelve un bloque markdown listo para concatenar al system prompt.

    Vacío si ambos archivos están sin contenido útil.
    """
    long_term = load_long_term().strip()
    progress = load_progress().strip()
    blocks: list[str] = []
    if long_term and len(long_term) > 40:
        blocks.append(
            "---\n## Belsebu — Memoria persistente (LongTermMEMORY.md)\n\n" + long_term
        )
    if progress and len(progress) > 40:
        # Solo las últimas N líneas para no saturar el contexto
        lines = progress.splitlines()
        if len(lines) > PROGRESS_MAX_LINES:
            lines = lines[: 4] + ["", "_(entradas anteriores truncadas)_", ""] + lines[-PROGRESS_MAX_LINES + 8 :]
        blocks.append(
            "---\n## Belsebu — Progreso de la sesión (progress.md)\n\n" + "\n".join(lines)
        )
    return "\n\n".join(blocks)


# ---------------------------------------------------------------------------
# Mutadores
# ---------------------------------------------------------------------------


def _safe_key(key: str) -> str:
    """Slug del key. ``key = "foo bar"`` → ``"foo-bar"``."""
    s = re.sub(r"[^a-z0-9\-_]+", "-", key.lower().strip())
    return s.strip("-") or "untitled"


def remember(key: str, value: str) -> str:
    """Agrega o reemplaza un hecho en LongTermMEMORY.md.

    Formato: ``- [key] value``. Si ya existe el key, se reemplaza la línea.
    Devuelve un mensaje de confirmación.
    """
    _ensure_paths()
    key_slug = _safe_key(key)
    value = value.strip()
    if not value:
        return "remember: value vacío"

    content = _long_term_path.read_text(encoding="utf-8")
    pattern = re.compile(r"^- \[" + re.escape(key_slug) + r"\] .*$", re.MULTILINE)
    new_line = f"- [{key_slug}] {value}"
    if pattern.search(content):
        content = pattern.sub(new_line, content)
        msg = f"updated memory: {key_slug}"
    else:
        # Append al final, asegurar newline previo
        if not content.endswith("\n"):
            content += "\n"
        content += new_line + "\n"
        msg = f"added memory: {key_slug}"

    # Compactación si excede cap: descartar las entradas más viejas (preserva header)
    if len(content.encode("utf-8")) > LONG_TERM_CAP_BYTES:
        header_match = re.match(r"^(# .*?\n.*?\n)", content, re.DOTALL)
        header = header_match.group(1) if header_match else "# Belsebu — Memoria de largo plazo\n\n"
        entries = re.findall(r"^- \[.+?\] .+$", content, re.MULTILINE)
        # Mantener las últimas 60 entradas (~más recientes son las que importan)
        kept = entries[-60:]
        content = header + "\n" + "\n".join(kept) + "\n"
        msg += " (compacted)"

    _long_term_path.write_text(content, encoding="utf-8")
    _log.info("remember: %s", msg)
    return msg


def forget(key: str) -> str:
    _ensure_paths()
    key_slug = _safe_key(key)
    content = _long_term_path.read_text(encoding="utf-8")
    pattern = re.compile(r"^- \[" + re.escape(key_slug) + r"\] .*\n?", re.MULTILINE)
    if not pattern.search(content):
        return f"forget: no encontré key {key_slug!r}"
    new_content = pattern.sub("", content)
    _long_term_path.write_text(new_content, encoding="utf-8")
    return f"forgot {key_slug}"


def log_progress(text: str) -> str:
    """Anexa una entrada timestamped a progress.md."""
    _ensure_paths()
    text = text.strip()
    if not text:
        return "log_progress: vacío"
    ts = time.strftime("%H:%M:%S")
    line = f"- `{ts}` {text}\n"
    with _progress_path.open("a", encoding="utf-8") as f:
        f.write(line)
    return f"logged: {text[:60]}"


def maybe_reset_progress() -> bool:
    """Si pasó más de N horas desde el último write a progress.md, lo limpia.

    Devuelve True si reseteó.
    """
    _ensure_paths()
    cfg = load_config()
    hours_threshold = float(cfg.get("memory.reset_progress_after_hours", 12))
    try:
        last_mtime = _progress_path.stat().st_mtime
        elapsed_hours = (time.time() - last_mtime) / 3600
    except OSError:
        return False
    if elapsed_hours < hours_threshold:
        return False
    _progress_path.write_text(
        f"# Belsebu — Progreso de sesión actual\n\n"
        f"_(reseteado tras {elapsed_hours:.1f}h de inactividad — sesión nueva arrancando {time.strftime('%Y-%m-%d %H:%M')})_\n\n",
        encoding="utf-8",
    )
    _log.info("progress.md reseteado por inactividad (%.1fh)", elapsed_hours)
    return True
