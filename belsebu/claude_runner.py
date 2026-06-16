"""Claude runner — invoca el CLI ``claude -p`` por subprocess y parsea la respuesta JSON.

Razones para usar subprocess en vez de Anthropic SDK:
  - 0 tokens extra al usuario (usa la suscripción OAuth del CLI).
  - Independiente del package ``anthropic`` (que requeriría API key).

Trade-offs:
  - No hay streaming verdadero (la respuesta llega completa al finalizar).
  - Las imágenes se referencian por path; Claude puede leerlas si tiene Read tool
    enabled en su workspace (CLI default lo tiene).
  - Cada call es ~500-2000ms de overhead más el tiempo de inferencia.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

from .config import Config, project_path
from .protocol import BelsebuResponse

_log = logging.getLogger(__name__)

# PID del subprocess claude actualmente corriendo. El coordinator lo usa para
# matarlo cuando recibe /interrupt mientras Claude estaba pensando.
_active_claude_pid: int | None = None
_active_claude_lock = threading.Lock()


def kill_active_claude() -> bool:
    """Si hay un subprocess claude corriendo, lo termina. Devuelve True si mató algo."""
    global _active_claude_pid
    with _active_claude_lock:
        pid = _active_claude_pid
        if pid is None:
            return False
    try:
        import psutil
        proc = psutil.Process(pid)
        proc.kill()  # SIGKILL equiv en Windows
        _log.info("Killed claude subprocess PID %s (interrupt)", pid)
        return True
    except Exception as exc:  # noqa: BLE001
        _log.warning("Could not kill claude PID %s: %s", pid, exc)
        return False

# El CLI a veces envuelve el JSON en fences ```json ... ``` o agrega prosa.
# Extraemos el primer bloque JSON balanceado que encontremos.
_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


class ClaudeAuthError(RuntimeError):
    pass


class ClaudeRunnerError(RuntimeError):
    pass


class ClaudeInterrupted(ClaudeRunnerError):
    """Se levanta cuando el subprocess claude fue terminado por /interrupt.

    El coordinator lo trata como "no error, just cancelled" — no emite el SSE
    error porque ya emitió interrupted antes.
    """
    pass


_HANDOFF_REQUEST_PROMPT = """[Sistema interno de Belsebu — context handoff]

Estás en un agentic loop largo, lleno de turnos y screenshots. Tu context
window se está llenando. Necesito que escribas un HANDOFF compacto para que
una sesión nueva (sin tu historial) pueda continuar exactamente donde estás.

Devolvé SOLO markdown sin fences, con esta estructura:

```
# Handoff

## Tarea original del usuario
<lo que pidió originalmente, una frase>

## Lo que ya se hizo
- Punto 1 (acción concreta + resultado)
- Punto 2
- ...

## Lo que falta para terminar
- Próximo paso 1
- Próximo paso 2

## Contexto crítico
- Paths, IDs, ventanas abiertas, decisiones tomadas que el siguiente turno necesita saber
```

Sé conciso pero completo — el agente nuevo no tiene tu historial. No
incluyas el JSON de tu próxima respuesta acá, solo el markdown del handoff.
"""


def request_handoff(cfg: Config, session_id: str, timeout_seconds: int = 60) -> str:
    """Le pide a la sesión actual de Claude que escriba un handoff structurado.

    Devuelve el markdown del handoff. Si falla, devuelve un placeholder mínimo
    para que el siguiente turno pueda al menos saber que hubo un reset.
    """
    binary = _resolve_claude_binary(cfg)
    args = [
        binary, "-p",
        "--output-format", "json",
        "--allowedTools", "Read",
        "--resume", session_id,
    ]
    _log.info("Requesting handoff from session %s...", session_id[:8])
    try:
        proc = subprocess.run(
            args,
            input=_HANDOFF_REQUEST_PROMPT,
            capture_output=True, text=True, encoding="utf-8",
            cwd=str(project_path()),
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        _log.warning("Handoff request timeout")
        return "# Handoff\n\n_(timeout — sin handoff structurado del modelo)_\n"
    except Exception as exc:  # noqa: BLE001
        _log.warning("Handoff request crashed: %s", exc)
        return f"# Handoff\n\n_(error: {exc})_\n"

    if proc.returncode != 0:
        return f"# Handoff\n\n_(claude returncode={proc.returncode})_\n"

    raw = (proc.stdout or "").strip()
    try:
        envelope = json.loads(raw)
        if isinstance(envelope, dict) and "result" in envelope:
            return str(envelope["result"]).strip()
    except json.JSONDecodeError:
        pass
    return raw or "# Handoff\n\n_(respuesta vacía)_\n"


def auth_check(cfg: Config) -> None:
    """Si ``claude.oauth_only`` está activo, falla si hay ``ANTHROPIC_API_KEY`` en env.

    Esto fuerza que el CLI use OAuth (sub Pro/Max) y no facture tokens del usuario.
    """
    if not cfg.get("claude.oauth_only", True):
        return
    if os.environ.get("ANTHROPIC_API_KEY"):
        raise ClaudeAuthError(
            "ANTHROPIC_API_KEY está presente en el environment. Quitala antes de "
            "arrancar Belsebu, o configurá claude.oauth_only=false en belsebu.yaml "
            "para autorizar billing por tokens."
        )


def _resolve_claude_binary(cfg: Config) -> str:
    """Resuelve el path al CLI `claude`. Busca en orden:

    1. ``claude.binary`` de la config si es una ruta absoluta y existe.
    2. ``which`` en PATH.
    3. Bundled con la VSCode extension de Anthropic (instalación más común en Windows).
    4. ``~/AppData/Local/Programs/claude-code/claude.exe``.
    """
    configured = cfg.get("claude.binary", "claude")

    # 1. Configured absolute path
    if configured and Path(configured).is_absolute() and Path(configured).exists():
        return configured

    # 2. PATH lookup
    found = shutil.which(configured)
    if found:
        return found

    # 3. Bundled con VSCode extension (path varía con la versión)
    import os
    vscode_ext_dir = Path(
        os.environ.get(
            "USERPROFILE", str(Path.home())
        )
    ) / ".vscode" / "extensions"
    if vscode_ext_dir.exists():
        candidates = sorted(
            vscode_ext_dir.glob("anthropic.claude-code-*/resources/native-binary/claude.exe"),
            reverse=True,  # versión más nueva primero
        )
        if candidates:
            return str(candidates[0])

    # 4. claude-code dedicated installer
    fallback = Path.home() / "AppData" / "Local" / "Programs" / "claude-code" / "claude.exe"
    if fallback.exists():
        return str(fallback)

    raise ClaudeRunnerError(
        f"No encontré el binario claude. Configurá claude.binary en config/belsebu.yaml "
        f"con la ruta absoluta, o instalá Claude Code (claude.ai/code)."
    )


def _read_system_prompt() -> str:
    path = project_path("config", "system_prompt.md")
    if not path.exists():
        raise ClaudeRunnerError(f"system_prompt.md no encontrado en {path}")
    base = path.read_text(encoding="utf-8")

    # Inyectar memoria persistente cross-sesión (LongTermMEMORY + progress) al
    # final del system prompt. Así Claude arranca cada turno con el contexto
    # acumulado del user sin tener que re-aprender nada.
    try:
        from .memory import load_memory_block
        mem = load_memory_block()
        if mem:
            return base + "\n\n" + mem
    except Exception as exc:  # noqa: BLE001
        _log.warning("No pude inyectar memoria al system prompt: %s", exc)
    return base


def _build_user_message(transcript: str, screen_path: str | Path | None) -> str:
    lines = [
        f'Transcripción del usuario (audio capturado por Win+B): "{transcript}"',
    ]
    if screen_path and Path(screen_path).exists():
        lines.append(f"Screenshot adjunto en: {screen_path}")
        lines.append(
            "Si la intención del usuario requiere ver lo que está en pantalla, "
            "usá tu tool Read para abrir esa imagen."
        )
    lines.append("\nResponde SÓLO con el JSON definido en el system prompt.")
    return "\n".join(lines)


def _build_loop_message(
    next_instruction: str,
    new_screen_path: str | Path | None,
    last_results: list[dict] | None,
    iteration: int,
    handoff_md: str | None = None,
) -> str:
    """Mensaje para turnos del loop agentic (iteración >= 2).

    Claude ya tiene el contexto de la sesión vía --resume. Le damos el resultado
    de las actions previas + screenshot actual para que evalúe.

    Si ``handoff_md`` está presente, esto es el PRIMER turno tras un context
    reset — el modelo es nuevo y necesita el handoff completo en lugar de
    asumir historial conversacional.
    """
    lines: list[str] = []

    if handoff_md:
        lines.append("[POST-HANDOFF: empezás esta sesión sin historial previo. Leé el handoff:]")
        lines.append(handoff_md.strip())
        lines.append("")
        lines.append(f"[Sos la iteración {iteration} del agentic loop, post-reset.]")
    else:
        lines.append(f"[Iteración {iteration} del agentic loop]")

    if last_results:
        lines.append("Resultado de las actions del turno anterior:")
        for i, r in enumerate(last_results, 1):
            ok = "OK" if r.get("ok") else "FAIL"
            detail = r.get("result") or r.get("error") or ""
            lines.append(f"  [{i}] {ok}: {detail[:200]}")
    if new_screen_path and Path(new_screen_path).exists():
        lines.append(f"Screenshot actual de la pantalla: {new_screen_path}")
        lines.append("Mirá la screenshot — usá Read si lo necesitás — y decidí el siguiente paso.")
    if next_instruction:
        lines.append(f'\nInstrucción que dejaste para este turno: "{next_instruction}"')
    lines.append(
        "Si la tarea original del usuario ya está completa, devolvé JSON con "
        '`next: null` y un `speak` corto confirmando. Si todavía falta, '
        "seguí con más actions y otro `next`."
    )
    return "\n".join(lines)


def _extract_json(raw: str) -> dict | None:
    """Extrae el primer JSON balanceado de la respuesta de Claude.

    Estrategia:
      1. Buscar ```json ... ``` o ``` ... ``` con un dict adentro.
      2. Si no, intentar parsear la salida cruda directamente.
      3. Si no, buscar el primer '{' y matchear balance.
    """
    raw = raw.strip()

    match = _JSON_FENCE_RE.search(raw)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass

    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass

    # Balance manual desde el primer '{'
    start = raw.find("{")
    if start == -1:
        return None
    depth = 0
    in_str = False
    escape = False
    for i, ch in enumerate(raw[start:], start=start):
        if escape:
            escape = False
            continue
        if ch == "\\":
            escape = True
            continue
        if ch == '"':
            in_str = not in_str
            continue
        if in_str:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                candidate = raw[start : i + 1]
                try:
                    return json.loads(candidate)
                except json.JSONDecodeError:
                    return None
    return None


def call_claude(
    cfg: Config,
    transcript: str | None = None,
    screen_path: str | Path | None = None,
    *,
    session_id: str | None = None,
    iteration: int = 1,
    next_instruction: str | None = None,
    last_results: list[dict] | None = None,
    handoff_md: str | None = None,
) -> BelsebuResponse:
    """Invoca ``claude -p`` con el prompt construido y devuelve una respuesta validada.

    Soporta el **agentic loop multi-turn**:

      - Iteración 1: ``transcript`` + ``screen_path``. No hay ``session_id``.
        Claude crea una sesión nueva; capturamos el ``session_id`` del output JSON.
      - Iteración 2+: ``session_id`` + ``next_instruction`` + ``last_results`` +
        ``screen_path`` (nuevo). Re-llama a Claude con ``--resume <id>`` para
        continuar la misma conversación sin re-enviar el system prompt.

    Si el parsing falla, devuelve ``BelsebuResponse.fallback(raw_text)`` que al
    menos permite hablar lo que Claude dijo.
    """
    auth_check(cfg)
    binary = _resolve_claude_binary(cfg)
    timeout = cfg.get("claude.timeout_seconds", 60)
    model = cfg.get("claude.model", "")

    # Build prompt según iteración
    if iteration == 1 or handoff_md is not None:
        # Iter 1 normal O primer turno post-handoff (sesión nueva, sin historial).
        # En ambos casos necesitamos el system prompt completo + memoria + handoff.
        system_prompt = _read_system_prompt()
        if handoff_md is not None:
            # Post-reset: el system prompt + handoff = contexto de arranque.
            user_message = _build_loop_message(
                next_instruction or "",
                screen_path,
                last_results,
                iteration,
                handoff_md=handoff_md,
            )
        else:
            user_message = _build_user_message(transcript or "", screen_path)
        full_prompt = system_prompt + "\n\n---\n\n" + user_message
    else:
        # Turnos siguientes con --resume: la sesión ya tiene el system prompt en memoria.
        full_prompt = _build_loop_message(
            next_instruction or "",
            screen_path,
            last_results,
            iteration,
        )

    # `--output-format json` da JSON con session_id, result, usage, etc.
    # `--resume <id>` continúa una sesión existente.
    # `--allowedTools` explícito para garantizar que Claude pueda leer screenshots
    # (Read), buscar info en web (WebFetch / WebSearch), ejecutar comandos (Bash).
    args: list[str] = [
        binary, "-p",
        "--output-format", "json",
        "--allowedTools", "Read,Write,Edit,WebFetch,WebSearch,Bash,Glob,Grep,Task",
    ]
    if model:
        args += ["--model", model]
    # --resume solo si hay session_id Y NO estamos en post-handoff (que arranca sesión nueva).
    if session_id and iteration > 1 and handoff_md is None:
        args += ["--resume", session_id]

    if iteration == 1:
        _log.info("Calling claude (iter 1) — transcript %d chars",
                  len(transcript) if transcript else 0)
    else:
        _log.info("Calling claude (iter %d) — resume %s, next=%r",
                  iteration, session_id[:8] if session_id else "?",
                  (next_instruction or "")[:80])

    global _active_claude_pid
    proc = subprocess.Popen(
        args,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=project_path(),
        encoding="utf-8",
    )
    with _active_claude_lock:
        _active_claude_pid = proc.pid
    try:
        try:
            raw, stderr = proc.communicate(input=full_prompt, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass
            raise ClaudeRunnerError(f"claude -p timeout tras {timeout}s") from exc
    finally:
        with _active_claude_lock:
            _active_claude_pid = None

    if proc.returncode != 0:
        # returncode negativo o no-cero — incluye los kills por interrupt.
        # Cuando el coordinator nos cancela, levantamos un error específico para
        # que el pipeline lo entienda como "interrupted, not real failure".
        if proc.returncode < 0 or proc.returncode == 1:
            raise ClaudeInterrupted(f"claude killed (returncode={proc.returncode})")
        stderr_tail = (stderr or "").strip()[-500:]
        raise ClaudeRunnerError(
            f"claude -p falló (returncode={proc.returncode}): {stderr_tail}"
        )

    raw = (raw or "").strip()
    if not raw:
        return BelsebuResponse.fallback("Claude devolvió respuesta vacía.")

    # Con --output-format json, el stdout es UN JSON con campos:
    #   { "type": "result", "subtype": "success", "result": "<texto del modelo>",
    #     "session_id": "<uuid>", "total_cost_usd": 0.0, "usage": {...} }
    # El "result" puede ser el JSON del schema BelsebuResponse, o el JSON envuelto
    # en ```json fences (depende de cómo lo emite el modelo).
    try:
        envelope = json.loads(raw)
    except json.JSONDecodeError:
        envelope = None

    captured_session_id: str | None = session_id
    inner_text = raw
    if isinstance(envelope, dict):
        captured_session_id = envelope.get("session_id") or captured_session_id
        inner_text = envelope.get("result") or raw

    data = _extract_json(inner_text)
    if data is None:
        _log.warning("No pude parsear JSON de Claude — fallback a texto crudo. Raw: %r", inner_text[:300])
        resp = BelsebuResponse.fallback(inner_text)
        resp.session_id = captured_session_id
        resp.iteration = iteration
        return resp

    try:
        resp = BelsebuResponse(**data)
    except Exception as exc:  # noqa: BLE001
        _log.warning("JSON de Claude no valida el schema (%s) — fallback.", exc)
        speak = str(data.get("speak", "")) if isinstance(data, dict) else inner_text
        resp = BelsebuResponse.fallback(speak or inner_text)

    resp.session_id = captured_session_id
    resp.iteration = iteration
    return resp
