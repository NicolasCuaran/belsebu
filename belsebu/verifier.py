"""Verifier agent — post-tarea sanity check.

Después de que el agentic loop termina (next: null), lanzamos un subprocess
``claude -p`` SEPARADO con prompt fijo de verificador. Recibe:

  - El pedido original del usuario (transcript)
  - Lista resumida de acciones ejecutadas + outcomes
  - Path a la última screenshot

Devuelve veredicto estructurado:

  {"verdict": "PASS" | "PARTIAL" | "FAIL", "reason": "<1 frase>", "confidence": 0-100}

Inspirado en el CitationAgent del paper de Anthropic Multi-Agent Research,
adaptado a desktop automation: en vez de verificar citas, verifica si la
ventana / archivo / estado resultante cumple lo que el user pidió.

Diseño: subprocess SEPARADO, no reusa la sesión del agente principal. Esto
es deliberado — queremos un evaluador independiente, calibrado para juzgar
con criterios duros, no para auto-felicitarse.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import Config, project_path
from .claude_runner import _resolve_claude_binary

_log = logging.getLogger(__name__)


@dataclass
class VerifyResult:
    verdict: str            # PASS | PARTIAL | FAIL | ERROR
    reason: str
    confidence: int         # 0-100
    raw: str = ""


@dataclass
class ProgressResult:
    decision: str           # CONTINUE | STOP_DONE | STOP_STUCK | ERROR
    reason: str
    confidence: int
    raw: str = ""


_PROMPT_TEMPLATE = """Sos el **verificador post-tarea** del asistente Belsebu. Tu único trabajo
es decir si el agente cumplió el pedido del usuario.

## Pedido original del usuario
"{transcript}"

## Resumen de lo que ejecutó el agente
{actions_summary}

{screenshot_line}

## Tu trabajo

Decidí UNO de estos veredictos:

- **PASS**: el pedido se cumplió completo. La evidencia (acciones + screenshot)
  lo respalda.
- **PARTIAL**: el agente hizo algo relacionado pero no completó todo lo pedido.
  Útil cuando una sub-tarea falló o quedó incompleta.
- **FAIL**: el agente no cumplió, ejecutó algo distinto, o las acciones fallaron.

## Criterios duros

1. **Funcionalidad** — ¿la acción produjo el efecto pedido?
2. **Completitud** — ¿se hicieron TODAS las partes del pedido?
3. **Evidencia** — ¿hay rastro objetivo (action ok=true, ventana en
   screenshot, archivo escrito)?

**Sé estricto**: si no hay evidencia clara, PARTIAL o FAIL. No premiés el
esfuerzo, premiá el resultado.

## Formato de respuesta (estricto)

Devolvé SOLO este JSON, sin texto extra:

```json
{{"verdict": "PASS" | "PARTIAL" | "FAIL", "reason": "<máx 200 chars>", "confidence": 0-100}}
```
"""


def _build_actions_summary(actions_log: list[dict]) -> str:
    """Resume las acciones para el verificador. Cap defensivo para evitar
    prompts gigantes — tomamos las últimas 25 acciones máx."""
    if not actions_log:
        return "_(el agente no ejecutó ninguna acción)_"
    last = actions_log[-25:]
    lines = []
    for i, a in enumerate(last, 1):
        atype = a.get("type") or a.get("action_type") or "?"
        ok = a.get("ok")
        result = (a.get("result") or "")[:200]
        error = (a.get("error") or "")
        if ok:
            lines.append(f"  {i}. {atype} → ok | {result}")
        else:
            lines.append(f"  {i}. {atype} → FAIL | {error[:200]}")
    if len(actions_log) > 25:
        lines.insert(0, f"  _(mostrando últimas 25 de {len(actions_log)} acciones)_")
    return "\n".join(lines)


_JSON_RE = re.compile(r"\{[^{}]*verdict[^{}]*\}", re.DOTALL)


def _parse_verdict(raw: str) -> VerifyResult:
    """Parsea la respuesta del verifier. Tolera ruido alrededor del JSON."""
    raw = raw.strip()

    # claude -p --output-format json envuelve en {"result": "...", "session_id": ...}
    try:
        envelope = json.loads(raw)
        if isinstance(envelope, dict) and "result" in envelope:
            raw = envelope["result"]
    except json.JSONDecodeError:
        pass

    m = _JSON_RE.search(raw)
    if not m:
        # Heurística: buscar PASS/PARTIAL/FAIL en el texto
        lower = raw.lower()
        if "pass" in lower and "fail" not in lower and "partial" not in lower:
            return VerifyResult("PASS", "(heurística, sin JSON)", 50, raw)
        if "partial" in lower:
            return VerifyResult("PARTIAL", "(heurística, sin JSON)", 40, raw)
        return VerifyResult("FAIL", "no pude parsear JSON del verificador", 0, raw[:300])

    try:
        data = json.loads(m.group(0))
        verdict = str(data.get("verdict", "FAIL")).upper()
        if verdict not in ("PASS", "PARTIAL", "FAIL"):
            verdict = "FAIL"
        reason = str(data.get("reason", ""))[:300]
        confidence = int(data.get("confidence", 50))
        confidence = max(0, min(100, confidence))
        return VerifyResult(verdict, reason, confidence, raw[:500])
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        return VerifyResult("FAIL", f"parse error: {exc}", 0, raw[:300])


_PROGRESS_PROMPT = """Sos el **evaluador intermedio** del asistente Belsebu. El agente está
ejecutando una tarea larga y queremos saber si vale la pena seguir o cortar.

## Pedido original del usuario
"{transcript}"

## Iteración actual: {iteration} de {max_iters}

## Acciones ejecutadas hasta ahora
{actions_summary}

{screenshot_line}

## Tu trabajo

Decidí UNO de:

- **CONTINUE**: el agente está progresando hacia el objetivo, vale la pena
  darle más turnos. Justificá con qué progreso ves.
- **STOP_DONE**: el agente YA cumplió el pedido (mirá screenshot/actions),
  pero por alguna razón no marcó next:null. Cortar el loop ya.
- **STOP_STUCK**: el agente está atascado — repite el mismo patrón, las
  últimas N acciones fallan o no avanzan. Cortar y reportar fail al user
  en vez de gastar más turnos.

## Criterios

1. **Progreso visible**: ¿la screenshot actual está más cerca del objetivo
   que al inicio? ¿Las últimas 3 acciones son distintas o repiten?
2. **Eficiencia**: si la tarea es simple y ya llevamos >5 iters sin completar,
   es probable que esté STUCK.
3. **Sé estricto con CONTINUE**: solo si ves progreso real.

## Respuesta (estricto)

```json
{{"decision": "CONTINUE" | "STOP_DONE" | "STOP_STUCK", "reason": "<máx 200 chars>", "confidence": 0-100}}
```
"""


def evaluate_progress(
    cfg: Config,
    transcript: str,
    actions_log: list[dict],
    current_screenshot: Path | str | None,
    iteration: int,
    max_iters: int,
    timeout_seconds: int = 60,
) -> ProgressResult:
    """Sanity check intra-loop. Decide si continuar o cortar.

    Diferencia con verify_task: éste corre DURANTE el loop, decide CONTINUE/STOP.
    verify_task corre AL FINAL, decide PASS/PARTIAL/FAIL.
    """
    binary = _resolve_claude_binary(cfg)
    actions_summary = _build_actions_summary(actions_log)
    screenshot_line = ""
    if current_screenshot:
        path = str(current_screenshot)
        if Path(path).exists():
            screenshot_line = f"## Screenshot actual\n\nPath: `{path}` (usá Read).\n"

    prompt = _PROGRESS_PROMPT.format(
        transcript=transcript,
        iteration=iteration,
        max_iters=max_iters,
        actions_summary=actions_summary,
        screenshot_line=screenshot_line,
    )

    args = [
        binary, "-p",
        "--output-format", "json",
        "--allowedTools", "Read",
    ]

    _log.info("Evaluator (iter %d/%d) — %d actions logged", iteration, max_iters, len(actions_log))
    try:
        proc = subprocess.run(
            args,
            input=prompt,
            capture_output=True, text=True, encoding="utf-8",
            cwd=str(project_path()),
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        return ProgressResult("ERROR", f"evaluator timeout {timeout_seconds}s", 0)
    except Exception as exc:  # noqa: BLE001
        return ProgressResult("ERROR", f"evaluator subprocess: {exc}", 0)

    if proc.returncode != 0:
        return ProgressResult("ERROR", f"returncode={proc.returncode}: {proc.stderr[-200:]}", 0)

    raw = (proc.stdout or "").strip()
    try:
        envelope = json.loads(raw)
        if isinstance(envelope, dict) and "result" in envelope:
            raw = envelope["result"]
    except json.JSONDecodeError:
        pass

    m = re.search(r"\{[^{}]*decision[^{}]*\}", raw, re.DOTALL)
    if not m:
        return ProgressResult("CONTINUE", "no parse — default continue", 30, raw[:300])
    try:
        data = json.loads(m.group(0))
        decision = str(data.get("decision", "CONTINUE")).upper()
        if decision not in ("CONTINUE", "STOP_DONE", "STOP_STUCK"):
            decision = "CONTINUE"
        return ProgressResult(
            decision,
            str(data.get("reason", ""))[:300],
            max(0, min(100, int(data.get("confidence", 50)))),
            raw[:500],
        )
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        return ProgressResult("CONTINUE", f"parse error: {exc}", 0, raw[:300])


def verify_task(
    cfg: Config,
    transcript: str,
    actions_log: list[dict],
    final_screenshot: Path | str | None,
    timeout_seconds: int = 90,
) -> VerifyResult:
    """Lanza un subprocess ``claude -p`` separado y devuelve el veredicto.

    No comparte session_id con el agente principal — es un proceso virgen
    cada vez, exclusivamente para juzgar.
    """
    binary = _resolve_claude_binary(cfg)
    actions_summary = _build_actions_summary(actions_log)

    screenshot_line = ""
    if final_screenshot:
        path = str(final_screenshot)
        if Path(path).exists():
            screenshot_line = (
                f"## Screenshot final\n\n"
                f"Path: `{path}`\n"
                f"Usá tu tool Read para inspeccionarla si necesitás evidencia visual.\n"
            )

    prompt = _PROMPT_TEMPLATE.format(
        transcript=transcript,
        actions_summary=actions_summary,
        screenshot_line=screenshot_line,
    )

    args = [
        binary, "-p",
        "--output-format", "json",
        "--allowedTools", "Read",   # solo Read — el verifier no debe ejecutar nada
    ]

    _log.info("Verifier llamando claude -p (%d chars prompt, %d actions)",
              len(prompt), len(actions_log))
    try:
        proc = subprocess.run(
            args,
            input=prompt,
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=str(project_path()),
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        return VerifyResult("ERROR", f"verifier timeout {timeout_seconds}s", 0)
    except Exception as exc:  # noqa: BLE001
        return VerifyResult("ERROR", f"verifier subprocess: {exc}", 0)

    if proc.returncode != 0:
        return VerifyResult(
            "ERROR",
            f"verifier returncode={proc.returncode}: {proc.stderr[-200:]}",
            0,
        )

    raw = (proc.stdout or "").strip()
    if not raw:
        return VerifyResult("ERROR", "verifier devolvió respuesta vacía", 0)

    return _parse_verdict(raw)
