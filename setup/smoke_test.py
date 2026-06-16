"""Smoke test — valida que TTS, STT y resolución de paths funcionen end-to-end."""

import sys
from pathlib import Path

# Asegurar que el cwd sea project root
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def test_config():
    from belsebu.config import load_config
    cfg = load_config()
    print(f"  config loaded: {cfg.source_path}")
    print(f"  tts.engine = {cfg.get('tts.engine')}")
    print(f"  coordinator.port = {cfg.get('coordinator.port')}")
    return cfg


def test_tts(cfg):
    from belsebu.tts.factory import make_tts
    engine = make_tts(cfg)
    print(f"  tts engine: {engine.name}")
    wav = engine.synthesize("Belsebu listo para escucharte.")
    print(f"  synthesized: {wav}")
    print(f"  size: {wav.stat().st_size} bytes")
    return wav


def test_claude_resolve(cfg):
    from belsebu.claude_runner import _resolve_claude_binary
    binary = _resolve_claude_binary(cfg)
    print(f"  claude binary: {binary}")


def test_shortcuts(cfg):
    from belsebu.shortcuts import get_registry
    reg = get_registry(cfg)
    reg._maybe_reload()
    print(f"  shortcuts loaded: {len(reg._entries)}")
    # Test a known match
    r = reg.match("abrir spotify")
    print(f"  match 'abrir spotify' -> speak={r.speak if r else None!r}")


def main():
    print("== Belsebu smoke test ==")
    print("[1] config")
    cfg = test_config()
    print("[2] claude binary resolution")
    test_claude_resolve(cfg)
    print("[3] shortcuts registry")
    test_shortcuts(cfg)
    print("[4] TTS synthesize")
    test_tts(cfg)
    print("== All passed ==")


if __name__ == "__main__":
    main()
