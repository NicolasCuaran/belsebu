"""Test rápido — transcribe un WAV existente para validar si CUDA funciona."""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from belsebu.stt.transcribe import transcribe, _cuda_dll_dirs
from belsebu.config import load_config

print(f"CUDA DLL dirs registered: {len(_cuda_dll_dirs)}")
for p in _cuda_dll_dirs:
    print(f"  {p}")

# Buscar un WAV existente
candidates = list(Path("../Rafael/shared/tmp").glob("*_audio.wav"))[:1]
if not candidates:
    candidates = list(Path("tmp").glob("*_audio.wav"))[:1]
if not candidates:
    print("No hay WAVs para probar.")
    sys.exit(1)

wav = candidates[0]
print(f"Transcribing: {wav}")

cfg = load_config()
t0 = time.time()
text = transcribe(wav, cfg)
elapsed = time.time() - t0
print(f"Transcript ({elapsed:.2f}s): {text!r}")

from belsebu.stt.transcribe import _model_device
print(f"Final device: {_model_device}")
