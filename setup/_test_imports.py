"""Smoke test — verifica que todos los módulos importen sin errores tras refactor."""
import sys
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

print("Importando belsebu.config...")
from belsebu.config import load_config
print("Importando belsebu.memory...")
from belsebu.memory import load_memory_block, remember, forget, log_progress
print("Importando belsebu.verifier...")
from belsebu.verifier import verify_task, evaluate_progress, VerifyResult, ProgressResult
print("Importando belsebu.claude_runner...")
from belsebu.claude_runner import call_claude, request_handoff
print("Importando belsebu.action_executor...")
from belsebu.action_executor import _HANDLERS, execute
print("Importando belsebu.coordinator...")
from belsebu.coordinator import _build_app
cfg = load_config()
app = _build_app(cfg)
print(f"\nTodo OK. Actions disponibles: {len(_HANDLERS)}")
print(f"  Memoria: {'remember' in _HANDLERS and 'forget' in _HANDLERS and 'log_progress' in _HANDLERS}")
print(f"  Memory block (preview): {load_memory_block()[:200]!r}")
