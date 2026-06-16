"""Entry point — `python -m belsebu` o `belsebu` (via console_scripts)."""

from __future__ import annotations

import argparse
import logging
import sys


def main() -> int:
    parser = argparse.ArgumentParser(prog="belsebu", description="Belsebu voice agent")
    parser.add_argument(
        "command",
        choices=["run", "hud", "version", "test-stt", "test-tts", "test-claude"],
        help="Subcommand to execute",
    )
    parser.add_argument("--config", default="config/belsebu.yaml", help="Path to config YAML")
    parser.add_argument("--text", help="Text input for test-tts / test-claude")
    parser.add_argument("--wav", help="WAV path for test-stt")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if args.command == "version":
        from . import __version__
        print(f"belsebu {__version__}")
        return 0

    if args.command == "run":
        from .coordinator import run_coordinator
        return run_coordinator(args.config)

    if args.command == "hud":
        from .hud.overlay import run_hud
        return run_hud(args.config)

    if args.command == "test-stt":
        from .stt.transcribe import transcribe
        if not args.wav:
            print("--wav required", file=sys.stderr)
            return 2
        print(transcribe(args.wav))
        return 0

    if args.command == "test-tts":
        from .tts.factory import make_tts
        from .config import load_config
        if not args.text:
            print("--text required", file=sys.stderr)
            return 2
        cfg = load_config(args.config)
        wav = make_tts(cfg).synthesize(args.text)
        print(wav)
        return 0

    if args.command == "test-claude":
        from .claude_runner import call_claude
        from .config import load_config
        if not args.text:
            print("--text required", file=sys.stderr)
            return 2
        cfg = load_config(args.config)
        response = call_claude(cfg, transcript=args.text, screen_path=None)
        print(response.model_dump_json(indent=2))
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
