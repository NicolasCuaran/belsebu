"""Coordinator — FastAPI app que orquesta el pipeline completo.

Endpoints:
  POST /trigger      — recibe {audio_path, screen_path, ts}, dispara la pipeline.
  GET  /status       — SSE stream con los stages en tiempo real.
  GET  /health       — liveness.
  GET  /capabilities — lista de actions soportadas y engines TTS disponibles.

La pipeline corre en BackgroundTasks (no bloquea la respuesta 200 del POST).
Eventos SSE emitidos: ``received``, ``transcribing``, ``transcript``, ``shortcut-hit``,
``thinking``, ``response``, ``action-result``, ``tts``, ``error``, ``done``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from pathlib import Path
from queue import Empty, SimpleQueue
from typing import Any

from fastapi import BackgroundTasks, FastAPI
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from .action_executor import execute_all
from .capture.recorder import get_recorder, list_input_devices
from .claude_runner import ClaudeInterrupted, ClaudeRunnerError, call_claude, kill_active_claude, request_handoff
from .config import Config, get_project_root, get_runtime_dirs, load_config
from .protocol import BelsebuResponse
from .shortcuts import get_registry
from .stt.transcribe import transcribe, warmup as stt_warmup
from .tts.factory import make_tts

_log = logging.getLogger(__name__)

_app: FastAPI | None = None
_cfg: Config | None = None
_sse_queue: SimpleQueue = SimpleQueue()

# Cache de transcripts precomputados para tests (saltar STT)
_TEST_TRANSCRIPTS: dict[int, str] = {}


def _make_silent_wav(path: Path, seconds: float = 0.5) -> None:
    """Genera un WAV silencioso mínimo para que el flow de /test/run pueda
    pasar por _wait_for_wav sin requerir audio real."""
    import struct
    import wave
    sample_rate = 16000
    n_frames = int(seconds * sample_rate)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * n_frames)

# Worker queue para procesar pipelines secuencialmente. Sin esto, FastAPI
# BackgroundTasks ejecuta múltiples _run_pipeline en threads del threadpool y
# los modelos (Whisper) no son thread-safe.
_pipeline_queue: SimpleQueue = SimpleQueue()
_pipeline_worker_started = False
_pipeline_worker_lock = threading.Lock()

# Epoch counter para cancelación. Cada nuevo trigger lo incrementa. El pipeline
# corriendo chequea entre stages — si ya no es el epoch actual, abortar.
# Esto + kill_active_claude() + stop_tts_playback() = interrupción cooperativa.
_current_epoch: int = 0
_epoch_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Payload schema
# ---------------------------------------------------------------------------


class TriggerPayload(BaseModel):
    audio_path: str
    screen_path: str = ""
    ts: int

    model_config = {"extra": "allow"}  # active_window u otros campos opcionales


class RecordStopPayload(BaseModel):
    """Cuerpo del POST /record/stop. AHK pasa ts + screen_path + active_window."""
    ts: int
    screen_path: str = ""

    model_config = {"extra": "allow"}


# ---------------------------------------------------------------------------
# SSE helpers
# ---------------------------------------------------------------------------


def _emit(event: str, **fields: Any) -> None:
    """Encola un evento SSE para el stream /status."""
    payload = {"stage": event, **fields, "ts": fields.get("ts") or int(time.time() * 1000)}
    _sse_queue.put(payload)
    _log.debug("SSE emit: %s %s", event, list(fields.keys()))


async def _sse_generator():
    """Generador asíncrono que drena _sse_queue al cliente conectado.

    Importante: ``SimpleQueue.get(timeout=1.0)`` es BLOQUEANTE y traba el event loop
    de uvicorn (worker default = 1). Usamos ``get_nowait()`` + ``asyncio.sleep`` para
    poll cooperativo. Si no hay eventos en 1 s, mandamos heartbeat para evitar que
    proxies / clientes cierren la conexión.
    """
    last_heartbeat = time.monotonic()
    while True:
        try:
            event = _sse_queue.get_nowait()
        except Empty:
            if time.monotonic() - last_heartbeat >= 1.0:
                yield {"event": "heartbeat", "data": json.dumps({"ts": int(time.time() * 1000)})}
                last_heartbeat = time.monotonic()
            await asyncio.sleep(0.05)
            continue
        yield {"event": "stage", "data": json.dumps(event)}


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------


def _wait_for_wav(path: Path, max_seconds: float = 8.0) -> bool:
    """Polling de estabilidad de tamaño del WAV. AHK manda /trigger después de
    matar ffmpeg + Sleep 250 ms, así que el archivo debería estar listo casi
    siempre — pero hacemos polling defensivo igual."""
    deadline = time.time() + max_seconds
    last_size = -1
    stable = 0
    while time.time() < deadline:
        try:
            size = path.stat().st_size
        except FileNotFoundError:
            time.sleep(0.1)
            continue
        if size > 0 and size == last_size:
            stable += 1
            if stable >= 2:
                return True
        else:
            stable = 0
        last_size = size
        time.sleep(0.1)
    return path.exists() and path.stat().st_size > 0


# ---------------------------------------------------------------------------
# Interrupción cooperativa
# ---------------------------------------------------------------------------


def _bump_epoch() -> int:
    """Incrementa el epoch global y devuelve el nuevo valor."""
    global _current_epoch
    with _epoch_lock:
        _current_epoch += 1
        return _current_epoch


def _is_current(epoch: int) -> bool:
    with _epoch_lock:
        return _current_epoch == epoch


def _drain_queue() -> int:
    """Vacía la queue de pipelines pendientes. Devuelve cuántos se descartaron."""
    drained = 0
    while True:
        try:
            _pipeline_queue.get_nowait()
            drained += 1
        except Empty:
            return drained


def _stop_tts_playback() -> None:
    """Para cualquier winsound.PlaySound en vuelo."""
    try:
        import winsound
        winsound.PlaySound(None, winsound.SND_PURGE)
    except Exception:  # noqa: BLE001 — sin winsound (no Windows) o ya parado
        pass


def interrupt_current() -> dict[str, Any]:
    """Cancela cualquier pipeline activo: mata claude subprocess, para TTS,
    drena la queue de pendientes, e incrementa el epoch para que el worker
    abandone lo que esté haciendo cuando llegue al siguiente checkpoint.
    """
    killed_claude = kill_active_claude()
    _stop_tts_playback()
    drained = _drain_queue()
    # Marcar workers paralelos como cancelled (no se pueden matar pero pierden contexto)
    try:
        from .orchestrator import kill_all_workers
        killed_workers = kill_all_workers()
    except Exception:  # noqa: BLE001
        killed_workers = 0
    new_epoch = _bump_epoch()
    _log.info(
        "Interrupt: epoch=%s, killed_claude=%s, drained=%s, workers=%s",
        new_epoch, killed_claude, drained, killed_workers,
    )
    _emit("interrupted", killed_claude=killed_claude, drained=drained,
          killed_workers=killed_workers, epoch=new_epoch)
    return {
        "epoch": new_epoch,
        "killed_claude": killed_claude,
        "drained_pending": drained,
        "killed_workers": killed_workers,
    }


def _play_tts(wav_path: Path) -> None:
    """Reproduce el WAV por el speaker en thread daemon. Interrumpible vía
    ``_stop_tts_playback`` (winsound SND_PURGE)."""

    def _runner(p=str(wav_path)):
        try:
            import winsound
            # SND_FILENAME = path, SND_ASYNC permite que sea cancelable por SND_PURGE
            # desde otro thread. Sin SND_ASYNC, PlaySound bloquea hasta terminar.
            winsound.PlaySound(p, winsound.SND_FILENAME | winsound.SND_ASYNC)
        except Exception as exc:  # noqa: BLE001
            _log.warning("PlaySound failed: %s", exc)

    threading.Thread(target=_runner, daemon=True).start()


def _run_pipeline(payload: TriggerPayload) -> None:
    """Pipeline completo: STT → (shortcut|Claude) → TTS → actions.

    Chequea cancelación (epoch mismatch) entre stages. Si fue interrumpido,
    abandona silenciosamente — el evento ``interrupted`` ya fue emitido por
    ``interrupt_current()``.
    """
    ts = payload.ts
    cfg = _cfg
    assert cfg is not None

    # Capturamos el epoch al arrancar; si cambia, este pipeline fue cancelado.
    with _epoch_lock:
        my_epoch = _current_epoch

    audio_path = Path(payload.audio_path)
    screen_path = Path(payload.screen_path) if payload.screen_path else None

    _emit("received", ts=ts, audio=str(audio_path))

    # ── Stage 1: STT ─────────────────────────────────────────────────────
    if not _wait_for_wav(audio_path):
        _emit("error", ts=ts, detail=f"WAV no llegó a estabilizarse: {audio_path}")
        return
    if not _is_current(my_epoch):
        return

    _emit("transcribing", ts=ts)
    # Test bypass: si /test/run inyectó un transcript precomputado para este ts,
    # usalo y salteá STT por completo.
    if ts in _TEST_TRANSCRIPTS:
        transcript = _TEST_TRANSCRIPTS.pop(ts)
        _log.info("[test bypass] usando transcript precomputado: %r", transcript[:80])
    else:
        try:
            transcript = transcribe(audio_path, cfg)
        except Exception as exc:  # noqa: BLE001
            _emit("error", ts=ts, detail=f"STT: {exc}")
            return

    if not _is_current(my_epoch):
        return
    if not transcript:
        _emit("error", ts=ts, detail="transcript vacío")
        return
    _emit("transcript", ts=ts, text=transcript)

    # ── Stage 2: Shortcut bypass ─────────────────────────────────────────
    registry = get_registry(cfg)
    sc_response = registry.match(transcript)
    if sc_response is not None:
        _emit("shortcut-hit", ts=ts)
        _run_response_collect(sc_response, ts, cfg, my_epoch)
        if _is_current(my_epoch):
            _emit("done", ts=ts, source="shortcut")
        return

    # ── Stage 3: Agentic loop ────────────────────────────────────────────
    # Iteración 1: prompt inicial con transcript + screenshot.
    # Iteración N>=2: si Claude marcó `next`, tomamos screenshot fresh y
    # re-llamamos con --resume <session_id>.
    max_iters = int(cfg.get("agent.max_iterations", 8))
    iter_wait_seconds = float(cfg.get("agent.iter_wait_seconds", 0.6))
    handoff_after = int(cfg.get("agent.handoff_after_turns", 0))

    session_id: str | None = None
    next_instruction: str | None = None
    last_results: list[dict] | None = None
    iteration = 1
    current_screen = screen_path
    pending_handoff: str | None = None
    turns_in_current_session = 0

    while iteration <= max_iters:
        if not _is_current(my_epoch):
            return

        _emit("thinking", ts=ts, iteration=iteration)
        try:
            response = call_claude(
                cfg,
                transcript=transcript if iteration == 1 else None,
                screen_path=current_screen,
                session_id=session_id,
                iteration=iteration,
                next_instruction=next_instruction,
                last_results=last_results,
            )
        except ClaudeInterrupted:
            _log.info("Claude interrumpido en iter %d", iteration)
            return
        except ClaudeRunnerError as exc:
            _log.error("Claude error iter %d: %s", iteration, exc)
            _emit("error", ts=ts, detail=f"claude (iter {iteration}): {exc}")
            return
        except Exception as exc:  # noqa: BLE001
            _log.exception("Claude unexpected error iter %d", iteration)
            _emit("error", ts=ts, detail=f"claude unexpected (iter {iteration}): {exc}")
            return

        if not _is_current(my_epoch):
            return

        # Capturar/actualizar session_id en el primer turno y tras un handoff
        if response.session_id and (iteration == 1 or pending_handoff is not None):
            session_id = response.session_id

        # El handoff (si lo había) ya se consumió en este turno
        if pending_handoff is not None:
            pending_handoff = None
            turns_in_current_session = 0

        turns_in_current_session += 1

        _emit(
            "response",
            ts=ts,
            iteration=iteration,
            speak=response.speak,
            action_count=len(response.actions),
            will_loop=bool(response.next),
        )

        # Ejecutar actions + TTS, capturando resultados para el próximo turno
        last_results = _run_response_collect(response, ts, cfg, my_epoch)

        # ¿Termina el loop?
        if not response.next:
            break

        next_instruction = response.next
        iteration += 1

        # Phase A.6 — Context reset + handoff structurado.
        # Si llevamos N turnos en la sesión actual, le pedimos un handoff y
        # arrancamos sesión nueva sin --resume.
        if (
            handoff_after > 0
            and session_id
            and turns_in_current_session >= handoff_after
            and iteration <= max_iters
        ):
            _emit("handoff-requested", ts=ts,
                  turns=turns_in_current_session, threshold=handoff_after)
            _log.info("Triggering handoff after %d turns in session %s",
                      turns_in_current_session, session_id[:8])
            handoff_md = request_handoff(cfg, session_id)

            handoff_dir = get_project_root() / ".belsebu" / "handoffs"
            handoff_dir.mkdir(parents=True, exist_ok=True)
            handoff_path = handoff_dir / f"{ts}_iter{iteration}.md"
            try:
                handoff_path.write_text(handoff_md, encoding="utf-8")
            except OSError:
                pass

            _emit("handoff-written", ts=ts, path=str(handoff_path),
                  chars=len(handoff_md))

            # Reset: descartamos session_id, el próximo call_claude arranca
            # sesión nueva con el handoff como contexto.
            session_id = None
            pending_handoff = handoff_md
            # No reseteamos `iteration` global (sigue contando turnos totales
            # para el cap), pero turns_in_current_session se resetea al
            # consumir el handoff en el próximo turno.

        # Esperar a que la UI termine de reaccionar y tomar screenshot fresh
        time.sleep(iter_wait_seconds)
        if not _is_current(my_epoch):
            return
        current_screen = _capture_fresh_screenshot(ts, iteration)
        _log.info("Loop iter %d → screenshot: %s, next: %r",
                  iteration, current_screen, next_instruction[:80])
        _emit("loop-iteration", ts=ts, next_iteration=iteration,
              instruction=next_instruction[:200])

        # Phase A.2 — Evaluator intra-loop: cada N iteraciones, sanity check.
        # Si STOP_DONE o STOP_STUCK, cortamos el loop antes de gastar más turnos.
        check_every = int(cfg.get("agent.progress_check_every", 0))
        if check_every > 0 and iteration % check_every == 0:
            try:
                from .verifier import evaluate_progress
                prog = evaluate_progress(
                    cfg,
                    transcript=transcript,
                    actions_log=last_results or [],
                    current_screenshot=current_screen,
                    iteration=iteration,
                    max_iters=max_iters,
                )
                _emit("progress-check", ts=ts, iteration=iteration,
                      decision=prog.decision, reason=prog.reason, confidence=prog.confidence)
                _log.info("Progress check iter %d: %s — %s", iteration, prog.decision, prog.reason)
                if prog.decision in ("STOP_DONE", "STOP_STUCK"):
                    _emit("loop-cut", ts=ts, by="evaluator",
                          decision=prog.decision, reason=prog.reason)
                    break
            except Exception as exc:  # noqa: BLE001
                _log.warning("Progress check falló: %s", exc)

    if iteration > max_iters:
        _emit("loop-truncated", ts=ts, max_iterations=max_iters,
              detail="Claude excedió el cap de iteraciones del loop")

    # ── Stage 4: Verifier post-tarea (Phase A.8) ─────────────────────────
    if _is_current(my_epoch) and cfg.get("agent.verifier_enabled", True):
        # Consolidamos acciones ejecutadas a partir de last_results
        # Hacemos screenshot fresh para que el verifier vea el estado FINAL
        try:
            verifier_shot = _capture_fresh_screenshot(ts, iteration + 1) if iteration > 0 else None
        except Exception:  # noqa: BLE001
            verifier_shot = None

        _emit("verifying", ts=ts)
        try:
            from .verifier import verify_task
            result = verify_task(
                cfg,
                transcript=transcript,
                actions_log=last_results or [],
                final_screenshot=verifier_shot,
                timeout_seconds=int(cfg.get("agent.verifier_timeout_seconds", 90)),
            )
            _emit(
                "verification",
                ts=ts,
                verdict=result.verdict,
                reason=result.reason,
                confidence=result.confidence,
            )
            _log.info("Verifier: %s (%d%%) — %s",
                      result.verdict, result.confidence, result.reason)
        except Exception as exc:  # noqa: BLE001
            _log.exception("Verifier crashed")
            _emit("verification", ts=ts, verdict="ERROR", reason=str(exc)[:200], confidence=0)

    if _is_current(my_epoch):
        _emit("done", ts=ts, source="claude", iterations=iteration)


def _run_response_collect(
    response: BelsebuResponse, ts: int, cfg: Config, my_epoch: int
) -> list[dict]:
    """Ejecuta una BelsebuResponse y devuelve los resultados de cada action para
    pasarlos al siguiente turno del loop. Versión moderna de _run_response."""
    actions = response.actions or []
    speak_text = (response.speak or "").strip()

    # Spawn TTS en thread daemon (interrumpible vía SND_PURGE).
    tts_thread = None
    if speak_text and _is_current(my_epoch):
        def _tts_worker(text=speak_text, _ts=ts, _epoch=my_epoch):
            try:
                engine = make_tts(cfg)
                wav = engine.synthesize(text)
                if not _is_current(_epoch):
                    return
                _emit("tts", ts=_ts, wav_path=str(wav))
                _play_tts(wav)
            except Exception as exc:  # noqa: BLE001
                _emit("error", ts=_ts, detail=f"tts: {exc}")

        tts_thread = threading.Thread(target=_tts_worker, daemon=True)
        tts_thread.start()

    # Run actions secuencial; juntar resultados para devolver al loop.
    results: list[dict] = []
    for action in actions:
        if not _is_current(my_epoch):
            return results
        from .action_executor import execute
        result = execute(action, cfg)
        results.append({"type": action.type, **result})
        _emit(
            "action-result",
            ts=ts,
            action_type=action.type,
            ok=result.get("ok", False),
            result=(result.get("result") or "")[:300],
            error=result.get("error"),
        )
        reload_target = result.get("_reload")
        if reload_target == "config":
            global _cfg
            _cfg = load_config(cfg.source_path)
            _emit("config-reloaded", ts=ts)
        elif reload_target == "shortcuts":
            _emit("shortcuts-reloaded", ts=ts)

    # Esperar TTS si arrancó (cap 30s, polling cooperativo)
    if tts_thread is not None:
        for _ in range(300):
            tts_thread.join(timeout=0.1)
            if not tts_thread.is_alive() or not _is_current(my_epoch):
                break

    return results


def _capture_fresh_screenshot(ts: int, iteration: int) -> Path | None:
    """Captura una nueva screenshot para el turno siguiente del loop."""
    from .capture.screen import capture_screen, ScreenCaptureError
    tmp_dir, _, _ = get_runtime_dirs()
    path = tmp_dir / f"{ts}_iter{iteration}_screen.png"
    try:
        return capture_screen(path, monitor_index=0)
    except ScreenCaptureError as exc:
        _log.warning("Fresh screenshot failed at iter %d: %s", iteration, exc)
        return None


# ---------------------------------------------------------------------------
# FastAPI app builder
# ---------------------------------------------------------------------------


def _pipeline_worker_loop() -> None:
    """Worker thread daemon que drena _pipeline_queue serialmente."""
    _log.info("Pipeline worker started")
    while True:
        payload = _pipeline_queue.get()  # blocking — daemon thread, ok
        try:
            _run_pipeline(payload)
        except Exception as exc:  # noqa: BLE001
            _log.exception("pipeline crashed (ts=%s): %s", payload.ts, exc)
            _emit("error", ts=payload.ts, detail=f"pipeline crashed: {exc}")


def _ensure_worker_started() -> None:
    global _pipeline_worker_started
    with _pipeline_worker_lock:
        if _pipeline_worker_started:
            return
        threading.Thread(target=_pipeline_worker_loop, daemon=True, name="belsebu-pipeline").start()
        _pipeline_worker_started = True


def _build_app(cfg: Config) -> FastAPI:
    app = FastAPI(title="Belsebu Coordinator", version="0.1.0")

    @app.on_event("startup")
    async def _on_startup():
        _log.info("Belsebu coordinator starting up...")
        _ensure_worker_started()
        # warmup STT en background (no bloquear el bind)
        threading.Thread(target=stt_warmup, args=(cfg,), daemon=True).start()
        # warmup TTS también
        try:
            make_tts(cfg).warmup()
        except Exception as exc:  # noqa: BLE001
            _log.warning("TTS warmup failed: %s", exc)

    @app.get("/health")
    async def health():
        return {"status": "ok", "ts": int(time.time() * 1000)}

    @app.get("/capabilities")
    async def capabilities():
        from .action_executor import _HANDLERS
        from .tts.factory import available_engines
        return {
            "actions": list(_HANDLERS),
            "tts_engines": available_engines(),
            "tts_active": cfg.get("tts.engine"),
            "stt_model": cfg.get("stt.model"),
        }

    @app.post("/trigger")
    async def trigger(payload: TriggerPayload):
        # Path legacy: AHK envía un audio_path ya grabado (ffmpeg side). Sigue
        # funcionando para compatibilidad / tests, pero el flujo principal es
        # ahora /record/start + /record/stop.
        depth = _pipeline_queue.qsize()
        _pipeline_queue.put(payload)
        return {"accepted": True, "ts": payload.ts, "queue_depth": depth + 1}

    @app.post("/record/start")
    async def record_start():
        """AHK keydown — cancela cualquier pipeline activo y arranca grabación con
        el mic default actual del sistema."""
        interrupt_current()
        rec = get_recorder()
        try:
            info = rec.start()
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)}
        ts = int(time.time() * 1000)
        _emit("recording-started", ts=ts, device=info.get("device"))
        return {"ok": True, "ts": ts, "device": info.get("device")}

    @app.post("/record/stop")
    async def record_stop(payload: RecordStopPayload):
        """AHK keyup — para la grabación, guarda el WAV, dispara el pipeline.

        Si la grabación duró <250ms, la descarta como click accidental.
        """
        rec = get_recorder()
        tmp_dir, _, _ = get_runtime_dirs()
        wav_path = tmp_dir / f"{payload.ts}_audio.wav"
        result = rec.stop(wav_path)

        if result is None:
            return {"ok": False, "reason": "not recording"}

        duration_ms = result["duration_ms"]
        if result.get("empty") or duration_ms < 250:
            _emit("recording-discarded", ts=payload.ts, duration_ms=duration_ms,
                  reason="too short" if duration_ms < 250 else "empty")
            return {"ok": True, "discarded": True, "duration_ms": duration_ms}

        # Encolar trigger con el WAV recién grabado
        trigger_payload = TriggerPayload(
            audio_path=result["path"],
            screen_path=payload.screen_path,
            ts=payload.ts,
        )
        _pipeline_queue.put(trigger_payload)
        _emit("recording-done", ts=payload.ts, duration_ms=duration_ms,
              device=result.get("device"))
        return {
            "ok": True,
            "ts": payload.ts,
            "duration_ms": duration_ms,
            "device": result.get("device"),
        }

    @app.get("/audio/devices")
    async def audio_devices():
        """Lista todos los inputs disponibles. Útil para debug."""
        return {"devices": list_input_devices()}

    @app.get("/workers")
    async def workers():
        """Lista workers paralelos activos/históricos (Phase B)."""
        from .orchestrator import list_workers
        return {"workers": list_workers()}

    @app.get("/training/runs")
    async def training_runs_list():
        """Lista los runs de entrenamiento ordenados por fecha desc."""
        from .config import get_project_root
        runs_dir = get_project_root() / "setup" / "training-reports"
        if not runs_dir.exists():
            return {"runs": []}
        out = []
        for d in sorted(runs_dir.iterdir(), reverse=True):
            if not d.is_dir():
                continue
            results_file = d / "results.json"
            if not results_file.exists():
                continue
            try:
                results = json.loads(results_file.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue
            passed = sum(1 for r in results if r.get("ok"))
            total = len(results)
            out.append({
                "id": d.name,
                "passed": passed,
                "total": total,
                "rate_pct": round(passed * 100 / total, 1) if total else 0,
                "tasks": [
                    {
                        "id": r.get("id"),
                        "ok": r.get("ok"),
                        "verdict": r.get("verdict"),
                        "reason": (r.get("reason") or "")[:300],
                        "duration_s": r.get("duration_s"),
                        "transcript": r.get("transcript"),
                    }
                    for r in results
                ],
            })
        return {"runs": out}

    @app.get("/training/runs/{run_id}")
    async def training_run_detail(run_id: str):
        """Detalle completo de un run específico (con events por tarea)."""
        from .config import get_project_root
        # Defensive: prevent path traversal
        if "/" in run_id or "\\" in run_id or ".." in run_id:
            return {"error": "invalid run_id"}
        results_file = get_project_root() / "setup" / "training-reports" / run_id / "results.json"
        if not results_file.exists():
            return {"error": "not found"}
        try:
            results = json.loads(results_file.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            return {"error": str(exc)}
        return {"id": run_id, "results": results}

    @app.get("/training/screenshot/{run_id}/{task_id}")
    async def training_screenshot(run_id: str, task_id: str):
        """Sirve el PNG del screenshot final de una tarea."""
        from fastapi.responses import FileResponse
        from .config import get_project_root
        if any(c in (run_id + task_id) for c in ("/", "\\", "..")):
            return {"error": "invalid id"}
        shot = get_project_root() / "setup" / "training-reports" / run_id / f"{task_id}.png"
        if not shot.exists():
            return {"error": "screenshot not found"}
        return FileResponse(str(shot), media_type="image/png")

    @app.get("/training/dashboard")
    async def training_dashboard():
        """Sirve el HTML del dashboard interactivo."""
        from fastapi.responses import FileResponse
        from .config import get_project_root
        dashboard = get_project_root() / "docs" / "training-dashboard.html"
        if not dashboard.exists():
            return {"error": f"dashboard not found at {dashboard}"}
        return FileResponse(str(dashboard), media_type="text/html")

    @app.post("/interrupt")
    async def interrupt():
        """Corta el pipeline activo, mata claude subprocess y TTS, drena la queue."""
        return interrupt_current()

    @app.post("/test/run")
    async def test_run(payload: dict):
        """Ejecuta una tarea sin audio ni AHK. Para training automatizado.

        Body:
          transcript: str       — texto del pedido al agente.
          screen_path: str?     — opcional; si no, captura una screenshot fresh.
          wait_for_done: bool   — si true (default), bloquea hasta done/error.
          timeout_seconds: int  — default 180.
          mute_tts: bool        — si true, suprime el TTS durante esta ejecución.

        Devuelve: lista de eventos SSE emitidos durante la ejecución + outcome.
        """
        transcript = (payload.get("transcript") or "").strip()
        if not transcript:
            return {"ok": False, "error": "transcript requerido"}

        # AISLAMIENTO: matar cualquier pipeline en vuelo de un test anterior que
        # haya dado timeout y siga corriendo. Sin esto los eventos late-arriving
        # de la tarea previa contaminan la queue de este test.
        interrupt_current()
        time.sleep(0.4)
        # Drenar lo que pueda quedar en _sse_queue de eventos viejos
        while True:
            try:
                _sse_queue.get_nowait()
            except Empty:
                break

        # Sub-cola para capturar SOLO eventos de este test
        from queue import SimpleQueue as _SQ
        test_queue: _SQ = _SQ()
        test_ts = int(time.time() * 1000)

        # Mute TTS si pedido (bypass durante training automatizado)
        mute_tts = bool(payload.get("mute_tts", False))

        # Monkey-patch _emit temporal — capturar SÓLO eventos de este ts.
        global _emit
        original_emit = _emit

        def _emit_dual(event: str, **fields):
            evt_ts = fields.get("ts")
            # Filtrar: sólo eventos del test actual (mismo ts) van a la cola del test
            if evt_ts == test_ts:
                payload_evt = {"stage": event, **fields}
                test_queue.put(payload_evt)
            # Si está muteado y es un emit "tts" no llamamos al PlaySound real.
            # Pero igual emitimos a sse_queue para que el HUD vea el stage.
            original_emit(event, **fields)

        _emit = _emit_dual

        # Mute TTS playback monkey-patch
        original_play_tts = None
        if mute_tts:
            global _play_tts
            original_play_tts = _play_tts

            def _no_op_play(_path):
                _log.debug("TTS playback muted (training)")
            _play_tts = _no_op_play

        try:
            # Screenshot inicial — fresh o el path provisto
            screen_path = payload.get("screen_path")
            if not screen_path:
                from .capture.screen import capture_screen
                tmp_dir, _, _ = get_runtime_dirs()
                shot = tmp_dir / f"test_{test_ts}_screen.png"
                try:
                    capture_screen(shot, monitor_index=0)
                    screen_path = str(shot)
                except Exception:  # noqa: BLE001
                    screen_path = ""

            # Crear un WAV silencioso para que el flow funcione sin tener que
            # bypassear el _wait_for_wav (que requiere archivo existente)
            tmp_dir, _, _ = get_runtime_dirs()
            silent_wav = tmp_dir / f"test_{test_ts}_silent.wav"
            _make_silent_wav(silent_wav)

            # Inyectar el transcript directamente saltándonos STT — pasamos un
            # marcador en el path y el _run_pipeline lo detecta.
            trigger_payload = TriggerPayload(
                audio_path=str(silent_wav),
                screen_path=screen_path,
                ts=test_ts,
            )
            # Inyectar transcript precomputado en un cache
            _TEST_TRANSCRIPTS[test_ts] = transcript

            _pipeline_queue.put(trigger_payload)

            timeout = float(payload.get("timeout_seconds", 180))
            wait_done = payload.get("wait_for_done", True)
            if not wait_done:
                return {"ok": True, "ts": test_ts, "transcript": transcript,
                        "note": "ejecutando en background"}

            # Drenar eventos hasta done/error o timeout
            events: list[dict] = []
            deadline = time.time() + timeout
            outcome = "timeout"
            while time.time() < deadline:
                try:
                    evt = test_queue.get(timeout=0.5)
                except Empty:
                    continue
                events.append(evt)
                if evt.get("stage") in ("done", "error"):
                    outcome = evt["stage"]
                    # Drenar lo que quede en buffer corto
                    while True:
                        try:
                            events.append(test_queue.get_nowait())
                        except Empty:
                            break
                    break

            return {
                "ok": outcome == "done",
                "ts": test_ts,
                "transcript": transcript,
                "outcome": outcome,
                "event_count": len(events),
                "events": events,
            }
        finally:
            _emit = original_emit
            if original_play_tts is not None:
                _play_tts = original_play_tts  # noqa: F841 — restore monkey-patch
            _TEST_TRANSCRIPTS.pop(test_ts, None)

    @app.get("/status")
    async def status():
        return EventSourceResponse(_sse_generator())

    return app


def run_coordinator(config_path: str = "config/belsebu.yaml") -> int:
    """Entry point para ``belsebu run``. Bloquea hasta SIGINT."""
    import uvicorn

    global _cfg, _app
    _cfg = load_config(config_path)
    _app = _build_app(_cfg)

    host = _cfg.get("coordinator.host", "127.0.0.1")
    port = int(_cfg.get("coordinator.port", 8766))
    log_level = _cfg.get("coordinator.log_level", "info")

    _log.info("Belsebu coordinator listening on %s:%s", host, port)
    uvicorn.run(_app, host=host, port=port, log_level=log_level)
    return 0
