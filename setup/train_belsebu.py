"""Belsebu — training runner autónomo.

Ejecuta un catálogo de tareas vía POST /test/run, hace screenshot post-ejecución,
le pide a Claude (vía `claude -p`, mismo OAuth que usa Belsebu) que evalúe si
la tarea se cumplió, y reporta tasa de éxito.

Diseñado para correr en el Escritorio Virtual 2 de Windows 11 mientras el user
trabaja en el 1.

Uso:
    python setup/train_belsebu.py                       # corre todas las tareas
    python setup/train_belsebu.py --filter spotify       # sólo tareas que matchean
    python setup/train_belsebu.py --no-switch-desktop    # no cambiar de escritorio
    python setup/train_belsebu.py --iterations 3         # repetir N veces

Salida: setup/training-reports/<timestamp>/report.md con tabla de PASS/FAIL +
JSON detallado por tarea (events, screenshots).
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# cmd.exe usa cp1252 por default → emojis y caracteres unicode rompen print.
# Reconfiguramos stdout/stderr para que escupan UTF-8.
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

from belsebu.config import load_config  # noqa: E402
from belsebu.claude_runner import _resolve_claude_binary  # noqa: E402
from belsebu.verifier import verify_task  # noqa: E402

COORD_BASE = "http://127.0.0.1:8766"


@dataclass
class Task:
    id: str
    transcript: str            # lo que el "user" diría
    success_criterion: str     # qué tiene que pasar para considerarlo éxito (en lenguaje natural)
    max_wait_s: int = 60       # cuánto esperar a que termine
    tags: list[str] = field(default_factory=list)
    # Si tras correrlo necesitamos un cleanup automático (cerrar app)
    cleanup_actions: list[dict] = field(default_factory=list)


# ── Catálogo de tareas ──────────────────────────────────────────────────────

TASKS: list[Task] = [
    Task(
        id="hour",
        transcript="qué hora es",
        success_criterion="Belsebu responde con la hora actual del sistema en formato HH:MM o similar.",
        tags=["info", "rapido"],
    ),
    Task(
        id="open-notepad",
        transcript="abrí el bloc de notas",
        success_criterion="Una ventana del Bloc de notas (notepad.exe) está abierta y visible en pantalla.",
        max_wait_s=30,
        tags=["apps", "open"],
        cleanup_actions=[{"type": "shell", "command": "taskkill /IM notepad.exe /F"}],
    ),
    Task(
        id="notepad-hello",
        transcript="abrí el bloc de notas y escribí hola mundo",
        success_criterion="El Bloc de notas está abierto Y contiene el texto 'hola mundo' visible.",
        max_wait_s=60,
        tags=["apps", "multistep", "type"],
        cleanup_actions=[{"type": "shell", "command": "taskkill /IM notepad.exe /F"}],
    ),
    Task(
        id="volume-up",
        transcript="subí el volumen tres veces",
        success_criterion="Belsebu ejecutó subir volumen, idealmente apareció el indicador de volumen en pantalla (puede no aparecer en la screenshot, en ese caso evaluá por las actions ejecutadas reportadas).",
        tags=["system", "hotkey"],
    ),
    Task(
        id="volume-mute",
        transcript="silenciá el audio",
        success_criterion="Belsebu ejecutó mute o silenciar el sistema.",
        tags=["system", "hotkey"],
    ),
    Task(
        id="spotify-play-paulo",
        transcript="reproducí Nena Maldición de Paulo Londra en Spotify",
        success_criterion="Spotify está abierto Y muestra la canción 'Nena Maldición' de Paulo Londra reproduciéndose o seleccionada en la búsqueda.",
        max_wait_s=45,
        tags=["spotify", "media"],
    ),
    Task(
        id="spotify-pause",
        transcript="pausá la música",
        success_criterion="Belsebu envió playpause (en la screenshot puede no notarse si Spotify no está en primer plano, evaluá por la action reportada).",
        tags=["spotify", "hotkey"],
    ),
    Task(
        id="switch-desktop-right",
        transcript="cambiá al escritorio de la derecha",
        success_criterion="Belsebu ejecutó switch_desktop direction right (puede que ya estés en el último; evaluá por la action reportada).",
        tags=["desktop"],
    ),
    Task(
        id="open-brave",
        transcript="abrí el navegador",
        success_criterion="Una ventana de Brave (o Chrome) está abierta y visible.",
        max_wait_s=20,
        tags=["apps", "open"],
        cleanup_actions=[
            {"type": "shell", "command": "taskkill /IM brave.exe /F"},
            {"type": "shell", "command": "taskkill /IM chrome.exe /F"},
        ],
    ),
    Task(
        id="brave-youtube",
        transcript="abrí el navegador y andá a youtube",
        success_criterion="Una pestaña de browser tiene youtube.com cargada.",
        max_wait_s=45,
        tags=["apps", "multistep", "browser"],
        cleanup_actions=[
            {"type": "shell", "command": "taskkill /IM brave.exe /F"},
            {"type": "shell", "command": "taskkill /IM chrome.exe /F"},
        ],
    ),
    Task(
        id="screenshot",
        transcript="tomá una captura de pantalla",
        success_criterion="Belsebu ejecutó la action screenshot y devolvió un path PNG válido (verás eso en los events).",
        tags=["util"],
    ),
    Task(
        id="files-count",
        transcript="contame cuántos archivos hay en mi carpeta de descargas",
        success_criterion="Belsebu respondió con un número (puede haber ejecutado shell o WebFetch interno; en el speak debería mencionar la cuenta).",
        tags=["files", "shell"],
    ),
    Task(
        id="paulo-info",
        transcript="decime cuál es la nacionalidad de paulo londra",
        success_criterion="Belsebu respondió que Paulo Londra es argentino (con o sin Córdoba o detalles extras).",
        tags=["web", "info"],
    ),
    Task(
        id="quijote-3-lines",
        transcript="buscá las tres primeras líneas del Quijote y escribilas en el bloc de notas",
        success_criterion="El Bloc de notas está abierto Y contiene texto del primer párrafo del Quijote (algo tipo 'En un lugar de la Mancha...' o similar).",
        max_wait_s=90,
        tags=["web", "multistep", "literature"],
        cleanup_actions=[{"type": "shell", "command": "taskkill /IM notepad.exe /F"}],
    ),
    Task(
        id="window-list",
        transcript="qué ventanas tengo abiertas ahora",
        success_criterion="Belsebu responde con una lista de ventanas/programas abiertos.",
        tags=["info", "system"],
    ),
]


# ── Verificación visual con Claude (subprocess) ─────────────────────────────


def claude_judge(
    cfg,
    task: Task,
    events: list[dict],
    final_screenshot: Path | None,
) -> tuple[bool, str]:
    """Pregunta a `claude -p` si la tarea cumplió el criterio.

    NUEVO (Phase A.2/A.8): primero corre el verify_task del módulo verifier
    (calibrado con criterios duros). Si devuelve ERROR, hace fallback al judge
    ad-hoc de antes para no romper compatibilidad.
    """
    # Construir lista de actions del agente desde events
    actions_log: list[dict] = []
    for e in events:
        if e.get("stage") == "action-result":
            actions_log.append({
                "type": e.get("action_type"),
                "ok": e.get("ok"),
                "result": e.get("result"),
                "error": e.get("error"),
            })

    # Augmentar transcript con criterio explícito de éxito de la task
    aug_transcript = f"{task.transcript}\n\n[CRITERIO DE ÉXITO ESPERADO: {task.success_criterion}]"

    try:
        vr = verify_task(
            cfg,
            transcript=aug_transcript,
            actions_log=actions_log,
            final_screenshot=final_screenshot,
            timeout_seconds=120,
        )
        if vr.verdict == "ERROR":
            # Fallback al judge ad-hoc original
            return _legacy_claude_judge(cfg, task, events, final_screenshot)
        passed = vr.verdict == "PASS"
        return (passed, vr.reason or vr.raw[:200])
    except Exception:  # noqa: BLE001 — defensive: cae a legacy
        return _legacy_claude_judge(cfg, task, events, final_screenshot)


def _legacy_claude_judge(
    cfg,
    task: Task,
    events: list[dict],
    final_screenshot: Path | None,
) -> tuple[bool, str]:
    """Judge ad-hoc original (pre-verifier). Fallback si verify_task falla."""
    binary = _resolve_claude_binary(cfg)

    events_summary: list[str] = []
    for e in events[-30:]:  # últimos 30 eventos
        stage = e.get("stage", "")
        if stage == "action-result":
            # Subimos el cap a 300 chars para no cortar paths largos como
            # rutas absolutas de screenshots (~95 chars) que aparecen como
            # `.png` truncado y confunden al judge.
            events_summary.append(
                f"  action {e.get('action_type')} ok={e.get('ok')} result={(e.get('result') or '')[:300]!r}"
            )
        elif stage in ("response", "speak"):
            events_summary.append(f"  {stage}: {(e.get('speak') or e.get('text') or '')[:250]!r}")
        elif stage in ("error",):
            events_summary.append(f"  ERROR: {(e.get('detail') or '')[:250]!r}")
        elif stage == "transcript":
            events_summary.append(f"  transcript: {(e.get('text') or '')[:250]!r}")

    prompt = f"""Sos un evaluador automático. Evaluá si la tarea siguiente fue cumplida.

TAREA QUE EL USUARIO PIDIÓ:
  "{task.transcript}"

CRITERIO DE ÉXITO:
  {task.success_criterion}

EVENTOS DEL AGENTE (últimos 30):
{chr(10).join(events_summary) if events_summary else '  (ninguno)'}

{"SCREENSHOT FINAL: " + str(final_screenshot) + chr(10) + "Si necesitás mirar, usá tu tool Read." if final_screenshot else "(sin screenshot final)"}

Respondé SÓLO con un objeto JSON sin texto extra:
{{"verdict": "PASS" | "FAIL", "reason": "<una frase, máx 200 chars>"}}
"""

    try:
        proc = subprocess.run(
            [binary, "-p", "--output-format", "json", "--allowedTools", "Read"],
            input=prompt,
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=str(PROJECT_ROOT),
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        return (False, "judge timeout")
    if proc.returncode != 0:
        return (False, f"judge failed: returncode={proc.returncode}: {proc.stderr[-150:]}")

    raw = (proc.stdout or "").strip()
    if not raw:
        return (False, "judge: respuesta vacía")

    try:
        envelope = json.loads(raw)
        inner = envelope.get("result") if isinstance(envelope, dict) else raw
    except json.JSONDecodeError:
        inner = raw

    # Extraer {"verdict": ..., "reason": ...} del texto inner
    import re
    m = re.search(r"\{[^{}]*verdict[^{}]*\}", inner, re.DOTALL)
    if not m:
        # Si no hay JSON, heurística mínima
        lower = inner.lower()
        if "pass" in lower and "fail" not in lower:
            return (True, "judge passed (heuristic)")
        return (False, f"judge: no parse. Raw: {inner[:200]!r}")
    try:
        parsed = json.loads(m.group(0))
        verdict = str(parsed.get("verdict", "FAIL")).upper()
        reason = str(parsed.get("reason", ""))[:200]
        return (verdict == "PASS", reason)
    except json.JSONDecodeError as exc:
        return (False, f"judge JSON parse: {exc}")


# ── Runner ──────────────────────────────────────────────────────────────────


def take_screenshot(out_path: Path) -> Path | None:
    try:
        import mss
        import mss.tools
        with mss.mss() as sct:
            mon = sct.monitors[0]
            img = sct.grab(mon)
            mss.tools.to_png(img.rgb, img.size, output=str(out_path))
        return out_path
    except Exception as exc:  # noqa: BLE001
        print(f"  ⚠ screenshot failed: {exc}", file=sys.stderr)
        return None


def execute_cleanup(cleanup_actions: list[dict]) -> None:
    """Cierra apps abiertas por la tarea para no contaminar la próxima."""
    for action in cleanup_actions:
        if action.get("type") == "shell":
            try:
                subprocess.run(
                    ["powershell", "-NoProfile", "-Command", action["command"]],
                    capture_output=True, text=True, timeout=10,
                )
            except Exception:  # noqa: BLE001
                pass


def switch_desktop(direction: str) -> None:
    """Cambia de virtual desktop usando pyautogui Win+Ctrl+→/←."""
    try:
        import pyautogui
        key = "right" if direction == "right" else "left"
        pyautogui.hotkey("winleft", "ctrlleft", key)
        time.sleep(0.7)
    except Exception as exc:  # noqa: BLE001
        print(f"  ⚠ switch_desktop {direction} failed: {exc}", file=sys.stderr)


def run_task(cfg, task: Task, out_dir: Path) -> dict[str, Any]:
    print(f"  ▸ [{task.id}] {task.transcript!r}")
    t0 = time.time()

    try:
        resp = httpx.post(
            f"{COORD_BASE}/test/run",
            json={
                "transcript": task.transcript,
                "wait_for_done": True,
                "timeout_seconds": task.max_wait_s,
                "mute_tts": True,   # silencio durante training
            },
            timeout=task.max_wait_s + 30,
        )
    except Exception as exc:  # noqa: BLE001
        return {
            "id": task.id,
            "transcript": task.transcript,
            "ok": False,
            "verdict": "FAIL",
            "reason": f"HTTP error: {exc}",
            "duration_s": time.time() - t0,
            "events": [],
        }

    if resp.status_code != 200:
        return {
            "id": task.id,
            "transcript": task.transcript,
            "ok": False,
            "verdict": "FAIL",
            "reason": f"HTTP {resp.status_code}: {resp.text[:200]}",
            "duration_s": time.time() - t0,
            "events": [],
        }

    data = resp.json()
    events = data.get("events", [])

    # Pausa breve para que la última acción "asiente"
    time.sleep(1.2)

    # Screenshot final
    shot = out_dir / f"{task.id}.png"
    take_screenshot(shot)

    # Veredicto Claude
    passed, reason = claude_judge(cfg, task, events, shot if shot.exists() else None)

    # Cleanup
    execute_cleanup(task.cleanup_actions)
    time.sleep(0.5)

    return {
        "id": task.id,
        "transcript": task.transcript,
        "outcome": data.get("outcome", "?"),
        "ok": passed,
        "verdict": "PASS" if passed else "FAIL",
        "reason": reason,
        "duration_s": round(time.time() - t0, 2),
        "event_count": len(events),
        "events": events,
        "screenshot": str(shot) if shot.exists() else None,
    }


def write_report(out_dir: Path, results: list[dict]) -> Path:
    report = out_dir / "report.md"
    passed = sum(1 for r in results if r["ok"])
    total = len(results)
    rate = passed * 100 / total if total else 0

    lines = [
        "# Belsebu — Training Report",
        "",
        f"**Tasa de éxito:** {passed}/{total} ({rate:.1f}%)",
        f"**Generado:** {time.strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        "## Resumen",
        "",
        "| # | ID | PASS/FAIL | Duración | Tarea | Razón |",
        "|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(results, 1):
        emoji = "✅" if r["ok"] else "❌"
        lines.append(
            f"| {i} | `{r['id']}` | {emoji} {r['verdict']} | {r['duration_s']}s | "
            f"{r['transcript'][:50]} | {r['reason'][:100]} |"
        )

    lines.append("")
    lines.append("## Detalles de fallos")
    lines.append("")
    fails = [r for r in results if not r["ok"]]
    if not fails:
        lines.append("_Sin fallos._")
    else:
        for r in fails:
            lines.append(f"### `{r['id']}` — {r['transcript']!r}")
            lines.append(f"- **Razón:** {r['reason']}")
            lines.append(f"- **Outcome:** {r.get('outcome')}")
            lines.append(f"- **Eventos:** {r['event_count']}")
            if r.get("screenshot"):
                lines.append(f"- **Screenshot:** `{r['screenshot']}`")
            # Últimos 5 eventos con info
            interesting = [
                e for e in r["events"]
                if e.get("stage") in ("error", "action-result", "response", "transcript")
            ][-6:]
            if interesting:
                lines.append("- **Últimos eventos:**")
                for e in interesting:
                    lines.append(f"  - `{e.get('stage')}` {json.dumps({k: v for k, v in e.items() if k not in ('stage', 'ts')}, ensure_ascii=False)[:300]}")
            lines.append("")

    report.write_text("\n".join(lines), encoding="utf-8")

    # JSON detallado completo
    (out_dir / "results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--filter", help="Substring para filtrar tareas por id o tags")
    parser.add_argument("--no-switch-desktop", action="store_true",
                        help="No cambiar al escritorio virtual 2")
    parser.add_argument("--iterations", type=int, default=1,
                        help="Repetir el set de tareas N veces (para estabilidad)")
    parser.add_argument("--only", nargs="+", help="Correr solamente estos ids de tarea")
    args = parser.parse_args()

    # Health check
    try:
        resp = httpx.get(f"{COORD_BASE}/health", timeout=3.0)
        if resp.status_code != 200:
            print(f"Coord no saludable: {resp.status_code}", file=sys.stderr)
            return 1
    except Exception as exc:  # noqa: BLE001
        print(f"Coord no responde en {COORD_BASE}: {exc}", file=sys.stderr)
        return 1

    cfg = load_config()

    # Filtrar tareas
    tasks_to_run = TASKS
    if args.only:
        tasks_to_run = [t for t in TASKS if t.id in args.only]
    if args.filter:
        f = args.filter.lower()
        tasks_to_run = [t for t in tasks_to_run if f in t.id.lower() or any(f in tag for tag in t.tags)]

    if not tasks_to_run:
        print("No hay tareas que matcheen el filtro.", file=sys.stderr)
        return 2

    # Output dir
    ts = time.strftime("%Y%m%d-%H%M%S")
    out_dir = PROJECT_ROOT / "setup" / "training-reports" / ts
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"\n🤖 Belsebu Training Runner")
    print(f"   Tareas: {len(tasks_to_run)}")
    print(f"   Iteraciones: {args.iterations}")
    print(f"   Reporte: {out_dir}")
    print()

    if not args.no_switch_desktop:
        print("📺 Cambiando al Escritorio 2 (Win+Ctrl+→)...")
        switch_desktop("right")
        time.sleep(1.5)

    all_results: list[dict] = []
    try:
        for iteration in range(1, args.iterations + 1):
            if args.iterations > 1:
                print(f"\n— Iteración {iteration}/{args.iterations} —")
            for task in tasks_to_run:
                result = run_task(cfg, task, out_dir)
                result["iteration"] = iteration
                all_results.append(result)
                emoji = "✅" if result["ok"] else "❌"
                print(f"     {emoji} {result['verdict']} — {result['reason'][:120]}")
    finally:
        if not args.no_switch_desktop:
            print("\n📺 Volviendo al Escritorio 1...")
            switch_desktop("left")

    report_path = write_report(out_dir, all_results)
    passed = sum(1 for r in all_results if r["ok"])
    total = len(all_results)
    rate = passed * 100 / total if total else 0

    print(f"\n{'═' * 60}")
    print(f"  Resultado: {passed}/{total} ({rate:.1f}%)")
    print(f"  Reporte: {report_path}")
    print(f"{'═' * 60}\n")

    return 0 if rate >= 80 else 1


if __name__ == "__main__":
    raise SystemExit(main())
