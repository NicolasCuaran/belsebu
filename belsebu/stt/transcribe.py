"""STT — faster-whisper wrapper. GPU si está disponible, CPU fallback transparente.

Reusa la lección aprendida en Rafael (ctranslate2 carga libs CUDA lazy, se debe atrapar
RuntimeError en model.transcribe() time, no en construcción).
"""

from __future__ import annotations

import logging
import os
import site
import sys
import threading
from pathlib import Path


def _register_cuda_dll_dirs() -> list[Path]:
    """Pone los dirs ``bin/`` de nvidia-cublas-cu12, nvidia-cudnn-cu12 y nvidia-cuda-nvrtc-cu12
    al frente del ``PATH`` del proceso, equivalente Windows de ``LD_LIBRARY_PATH``.

    ctranslate2.dll llama internamente ``LoadLibraryW("cublas64_12.dll")`` en la primera
    inferencia. La API ``os.add_dll_directory()`` (Py 3.8+) sólo afecta DLLs cargadas
    directamente por Python; las dependencias transitivas que otra DLL cargue siguen el
    loader nativo, que se rige por ``PATH``. Por eso mutamos ``PATH`` también.

    Debe llamarse ANTES del primer ``WhisperModel(device="cuda")``. Idempotente.

    Devuelve la lista de dirs que se sumaron.
    """
    if not sys.platform.startswith("win"):
        return []

    sp_dirs = [Path(p) for p in site.getsitepackages()] + [
        Path(site.getusersitepackages())
    ]
    registered: list[Path] = []
    for sp in sp_dirs:
        for sub in ("nvidia/cublas/bin", "nvidia/cudnn/bin", "nvidia/cuda_nvrtc/bin"):
            cand = sp / sub
            if cand.is_dir() and cand not in registered:
                # 1) Loader Python (DLLs importadas directo)
                try:
                    os.add_dll_directory(str(cand))
                except (FileNotFoundError, OSError):
                    pass
                # 2) Loader nativo (dependencias transitivas como ctranslate2 → cublas)
                current_path = os.environ.get("PATH", "")
                if str(cand) not in current_path:
                    os.environ["PATH"] = str(cand) + os.pathsep + current_path
                registered.append(cand)
    return registered


_cuda_dll_dirs = _register_cuda_dll_dirs()

from faster_whisper import WhisperModel  # noqa: E402  — debe ir DESPUÉS del registry

from ..config import Config

_log = logging.getLogger(__name__)
if _cuda_dll_dirs:
    _log.debug("Registered CUDA DLL dirs: %s", [str(p) for p in _cuda_dll_dirs])

# Cache módulo-level del modelo. Primera transcripción carga ~488 MB y tarda ~2-30s
# según device. Subsiguientes son ~1-2s.
_model: WhisperModel | None = None
_model_device: str | None = None

# CTranslate2 no es thread-safe en ``transcribe()`` sobre el mismo modelo. Si dos
# pipelines corren en paralelo (FastAPI BackgroundTasks usa threadpool por default),
# el segundo se cuelga sin error visible. Serializamos con este lock.
_stt_lock = threading.Lock()

# Una vez que CUDA falla por libs ausentes (cublas/cudnn), no tiene sentido reintentar
# en cada trigger. Marcamos un flag global y forzamos CPU directamente.
_cuda_broken: bool = False

# ctranslate2 raise RuntimeError("Library libcublas.so.12 is not found or cannot be loaded")
# o equivalente Windows ("cublasLt64") cuando faltan las CUDA libs. Substring que matcheamos
# para hacer fallback transparente a CPU. Descubierto vía gsd-debug en Rafael (2026-05-16).
_CUDA_LIB_MISSING_FRAGMENTS = (
    "not found or cannot be loaded",
    "cudnn",
    "cublas",
)


class STTError(RuntimeError):
    pass


def _decide_device(cfg_device: str) -> str:
    if _cuda_broken:
        return "cpu"
    if cfg_device == "auto":
        # Heurística: ¿está nvidia-smi en PATH? Si sí, intentamos cuda.
        import shutil
        return "cuda" if shutil.which("nvidia-smi") else "cpu"
    return cfg_device


def _load_model(cfg: Config, force_cpu: bool = False) -> tuple[WhisperModel, str]:
    """Carga el modelo. Cachea para reuso. ``force_cpu`` ignora la config y baja a CPU."""
    global _model, _model_device

    model_size = cfg.get("stt.model", "small")
    device = "cpu" if force_cpu else _decide_device(cfg.get("stt.device", "auto"))
    compute_type = (
        cfg.get("stt.compute_type_cpu", "int8")
        if device == "cpu"
        else cfg.get("stt.compute_type_gpu", "int8_float16")
    )

    # Si ya tenemos un modelo cargado en el mismo device, reusar.
    if _model is not None and _model_device == device:
        return _model, device

    _log.info("Loading faster-whisper %s on %s (%s)...", model_size, device, compute_type)
    _model = WhisperModel(model_size, device=device, compute_type=compute_type)
    _model_device = device
    return _model, device


def transcribe(wav_path: str | Path, cfg: Config | None = None) -> str:
    """Transcribe un WAV mono 16k y devuelve el texto. Lanza ``STTError`` si falla.

    Si ``cfg`` no se pasa, carga la config por default.

    Thread-safe: serializa todo el flujo con ``_stt_lock``. CTranslate2 no soporta
    transcripción concurrente sobre el mismo WhisperModel.
    """
    if cfg is None:
        from ..config import load_config
        cfg = load_config()

    wav_path = Path(wav_path)
    if not wav_path.exists():
        raise STTError(f"WAV no existe: {wav_path}")

    language = cfg.get("stt.language", "es")
    global _cuda_broken

    # VAD: skipea silencios al transcribir. Mejora latencia ~30-50% en grabaciones
    # con pausas (que es lo típico de hold-to-talk). Silero VAD viene bundled con
    # faster-whisper, no requiere instalar nada extra.
    vad_filter = cfg.get("stt.vad_filter", True)
    vad_params = {
        "min_silence_duration_ms": cfg.get("stt.vad_min_silence_ms", 500),
        "speech_pad_ms": cfg.get("stt.vad_pad_ms", 200),
    } if vad_filter else None

    transcribe_kwargs = {
        "language": language,
        "beam_size": 1,
        "vad_filter": vad_filter,
    }
    if vad_params:
        transcribe_kwargs["vad_parameters"] = vad_params

    with _stt_lock:
        try:
            model, device = _load_model(cfg)
            try:
                segments, _info = model.transcribe(str(wav_path), **transcribe_kwargs)
                return " ".join(s.text.strip() for s in segments).strip()
            except RuntimeError as exc:
                if device != "cuda" or not _matches_cuda_missing(str(exc)):
                    raise
                _cuda_broken = True
                _log.warning(
                    "CUDA inference failed (%s) — falling back to CPU permanently. "
                    "Agregá las DLLs de cublas/cudnn al PATH (Windows) para volver a "
                    "GPU. Próximos triggers irán directo a CPU sin reintentar CUDA.",
                    exc,
                )
                cpu_model, _ = _load_model(cfg, force_cpu=True)
                segments, _info = cpu_model.transcribe(str(wav_path), **transcribe_kwargs)
                return " ".join(s.text.strip() for s in segments).strip()
        except FileNotFoundError as exc:
            raise STTError(f"Modelo o WAV no encontrado: {exc}") from exc


def _matches_cuda_missing(message: str) -> bool:
    lower = message.lower()
    return any(frag in lower for frag in _CUDA_LIB_MISSING_FRAGMENTS)


def warmup(cfg: Config | None = None) -> None:
    """Pre-carga el modelo. Llamarlo al startup del coordinador para evitar el lag
    de la primera transcripción real.
    """
    if cfg is None:
        from ..config import load_config
        cfg = load_config()
    _load_model(cfg)
    _log.info("STT warmed up.")
