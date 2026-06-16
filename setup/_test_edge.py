"""Quick test — sintetizar con Edge TTS y reproducir."""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from belsebu.tts.factory import make_tts
from belsebu.config import load_config

cfg = load_config()
print(f"Engine activo: {cfg.get('tts.engine')}")
print(f"Voz Edge: {cfg.get('tts.edge.voice')}")
engine = make_tts(cfg)
print(f"Cargado: {engine.name}")

texto = "Hola, soy Belsebu. Ahora hablo con voz neuronal argentina, mucho más natural que antes."
t0 = time.time()
wav = engine.synthesize(texto)
elapsed = time.time() - t0
print(f"Sintetizado en {elapsed:.2f}s: {wav}")
print(f"Tamaño: {wav.stat().st_size} bytes")

# Reproducir (bloqueante para escuchar)
import winsound
print("Reproduciendo...")
winsound.PlaySound(str(wav), winsound.SND_FILENAME)
print("Listo.")
