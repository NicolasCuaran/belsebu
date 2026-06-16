"""Belsebu — orchestrator-workers paradigm (Phase B.3 + B.4).

Inspirado en Anthropic Multi-Agent Research System. El "Lead" (el agente
principal que corre el agentic loop) puede **spawnear workers paralelos**
(subprocess `claude -p` independientes) para investigar/ejecutar aspectos
distintos de una tarea grande en paralelo.

**Files-as-comms**: cada worker tiene un trío de archivos en ``tmp/workers/``:
  - ``<id>_task.json``    → input que el lead escribe antes de spawn
  - ``<id>_status.txt``   → "running" | "done" | "error" | "timeout"
  - ``<id>_result.json``  → output que el worker escribe al terminar

Comunicación via filesystem (atómica por rename), no via sockets/pipes.
Patrón mencionado explícitamente en Anthropic "Harness Design": *"one agent
would write a file, another agent would read it and respond"*.

Reglas de escalado (system prompt regla 14):
  - Tarea simple (1 acción, 1 paso) → ejecutar inline, NO spawn worker.
  - Tarea con varios aspectos independientes (ej. "mientras abrís X
    investigá Y") → spawn 2-4 workers paralelos.
  - Spawn excesivo: evitar. Max 5 workers concurrentes.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from .config import Config, get_runtime_dirs

_log = logging.getLogger(__name__)

# Estado global de workers en vuelo
_active_workers: dict[str, dict[str, Any]] = {}
_workers_lock = threading.Lock()

MAX_CONCURRENT_WORKERS = 5
DEFAULT_WORKER_BUDGET = 90


def _workers_dir() -> Path:
    tmp, _, _ = get_runtime_dirs()
    d = tmp / "workers"
    d.mkdir(exist_ok=True)
    return d


def _atomic_write(path: Path, content: str) -> None:
    """Write atómico con rename. Evita que el lead lea un archivo a medio escribir."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def _read_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def _read_status(worker_id: str) -> str:
    f = _workers_dir() / f"{worker_id}_status.txt"
    if not f.exists():
        return "unknown"
    try:
        return f.read_text(encoding="utf-8").strip()
    except OSError:
        return "unknown"


def _set_status(worker_id: str, status: str) -> None:
    _atomic_write(_workers_dir() / f"{worker_id}_status.txt", status)


def spawn_worker(
    cfg: Config,
    task: str,
    budget_seconds: int = DEFAULT_WORKER_BUDGET,
    *,
    parent_context: str | None = None,
) -> dict[str, Any]:
    """Lanza un subprocess ``claude -p`` paralelo para una sub-tarea acotada.

    El worker recibe un prompt minimalista (solo system prompt base + task),
    sin el contexto del loop del lead. Esto es deliberado: el worker se
    focaliza en SU tarea, devuelve resultado, no mantiene historial.

    Devuelve dict con worker_id + estado inicial. El lead consulta el resultado
    con ``read_worker_result(worker_id, wait_seconds=N)`` cuando esté listo.
    """
    # Limitar concurrencia
    with _workers_lock:
        active = sum(
            1 for w in _active_workers.values() if w.get("status") == "running"
        )
        if active >= MAX_CONCURRENT_WORKERS:
            return {
                "ok": False,
                "error": f"max {MAX_CONCURRENT_WORKERS} workers concurrentes alcanzado",
                "active": active,
            }

    worker_id = uuid.uuid4().hex[:10]
    wdir = _workers_dir()

    task_payload = {
        "worker_id": worker_id,
        "task": task,
        "budget_seconds": budget_seconds,
        "parent_context": parent_context,
        "spawned_at": time.time(),
    }
    _atomic_write(wdir / f"{worker_id}_task.json", json.dumps(task_payload, ensure_ascii=False))
    _set_status(worker_id, "running")

    def _worker_thread() -> None:
        from .claude_runner import call_claude, ClaudeRunnerError
        try:
            # Augmentar la task con contexto si hay
            full_task = task
            if parent_context:
                full_task = (
                    f"[Sos un WORKER spawneado por el agente principal de Belsebu. "
                    f"Tu tarea es acotada y específica. Devolvé resultado conciso.]\n\n"
                    f"Contexto del lead: {parent_context}\n\n"
                    f"Tu tarea: {task}"
                )

            response = call_claude(
                cfg,
                transcript=full_task,
                screen_path=None,
                session_id=None,
                iteration=1,
            )

            result = {
                "worker_id": worker_id,
                "speak": response.speak,
                "actions": [a.model_dump() for a in response.actions],
                "next": response.next,
                "session_id": response.session_id,
                "completed_at": time.time(),
                "duration_s": round(time.time() - task_payload["spawned_at"], 2),
            }
            _atomic_write(wdir / f"{worker_id}_result.json",
                          json.dumps(result, ensure_ascii=False))
            _set_status(worker_id, "done")
            _log.info("Worker %s completed in %.1fs", worker_id, result["duration_s"])
        except ClaudeRunnerError as exc:
            _atomic_write(wdir / f"{worker_id}_result.json",
                          json.dumps({"worker_id": worker_id, "error": str(exc)}))
            _set_status(worker_id, "error")
            _log.warning("Worker %s failed: %s", worker_id, exc)
        except Exception as exc:  # noqa: BLE001
            _atomic_write(wdir / f"{worker_id}_result.json",
                          json.dumps({"worker_id": worker_id, "error": f"unexpected: {exc}"}))
            _set_status(worker_id, "error")
            _log.exception("Worker %s crashed", worker_id)
        finally:
            with _workers_lock:
                if worker_id in _active_workers:
                    _active_workers[worker_id]["status"] = _read_status(worker_id)

    t = threading.Thread(target=_worker_thread, daemon=True, name=f"belsebu-worker-{worker_id}")
    t.start()

    with _workers_lock:
        _active_workers[worker_id] = {
            "thread": t,
            "task": task[:120],
            "status": "running",
            "started_at": time.time(),
            "budget_seconds": budget_seconds,
        }

    _log.info("Spawned worker %s: %r (budget=%ds)", worker_id, task[:80], budget_seconds)
    return {
        "ok": True,
        "worker_id": worker_id,
        "task": task[:120],
        "status": "running",
        "budget_seconds": budget_seconds,
    }


def read_worker_result(worker_id: str, wait_seconds: float = 0) -> dict[str, Any]:
    """Lee el resultado de un worker. Si ``wait_seconds > 0``, polling hasta
    que el status sea final (done/error/timeout) o se cumpla el deadline.
    """
    wdir = _workers_dir()

    if wait_seconds > 0:
        deadline = time.time() + wait_seconds
        while time.time() < deadline:
            status = _read_status(worker_id)
            if status in ("done", "error", "timeout"):
                break
            time.sleep(0.4)

    status = _read_status(worker_id)
    result = _read_json(wdir / f"{worker_id}_result.json")
    task = _read_json(wdir / f"{worker_id}_task.json")

    return {
        "worker_id": worker_id,
        "status": status,
        "task": (task or {}).get("task", "")[:200],
        "result": result,
    }


def list_workers(active_only: bool = False) -> list[dict[str, Any]]:
    """Devuelve la lista de workers conocidos (en memoria + en filesystem)."""
    out: list[dict[str, Any]] = []
    with _workers_lock:
        for wid, meta in _active_workers.items():
            status = _read_status(wid)
            if active_only and status not in ("running",):
                continue
            out.append({
                "worker_id": wid,
                "task": meta.get("task", "")[:120],
                "status": status,
                "started_at": meta.get("started_at"),
                "elapsed_s": round(time.time() - meta.get("started_at", time.time()), 1),
                "budget_seconds": meta.get("budget_seconds"),
            })
    return out


def cleanup_finished_workers(max_age_seconds: float = 600) -> int:
    """Borra archivos de workers terminados hace más de N segundos.
    Llamado periódicamente para no acumular basura en tmp/workers/."""
    wdir = _workers_dir()
    now = time.time()
    removed = 0
    for status_file in wdir.glob("*_status.txt"):
        try:
            if now - status_file.stat().st_mtime < max_age_seconds:
                continue
            status = status_file.read_text(encoding="utf-8").strip()
            if status not in ("done", "error", "timeout"):
                continue
            worker_id = status_file.stem.replace("_status", "")
            for suffix in ("_task.json", "_result.json", "_status.txt"):
                f = wdir / f"{worker_id}{suffix}"
                if f.exists():
                    f.unlink()
            with _workers_lock:
                _active_workers.pop(worker_id, None)
            removed += 1
        except OSError:
            continue
    return removed


def kill_all_workers() -> int:
    """Marca todos los workers activos como cancelled. Los threads daemon
    morirán cuando el coord termine (Python no permite matar threads
    arbitrariamente). Usado al recibir /interrupt."""
    killed = 0
    with _workers_lock:
        for worker_id in list(_active_workers.keys()):
            status = _read_status(worker_id)
            if status == "running":
                _set_status(worker_id, "cancelled")
                killed += 1
    return killed
