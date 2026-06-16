"""Inspecciona los 3 fails de regresión del run 2."""
import json
import sys

sys.stdout.reconfigure(encoding="utf-8")
data = json.load(open(
    r"setup\training-reports\20260517-181717\results.json",
    encoding="utf-8",
))

for task_id in ["notepad-hello", "spotify-play-paulo", "quijote-3-lines"]:
    task = next(r for r in data if r["id"] == task_id)
    print(f"\n{'='*60}")
    print(f"  {task_id} ({task['verdict']})")
    print(f"{'='*60}")
    print(f"transcript: {task['transcript']!r}")
    print(f"outcome: {task.get('outcome')}, events: {task['event_count']}, dur: {task['duration_s']}s")
    print(f"reason: {task['reason']}")
    print("\n-- Eventos clave --")
    for e in task["events"]:
        stage = e.get("stage", "")
        if stage in ("response", "action-result", "error", "transcript", "thinking", "tts", "done"):
            extra = {k: v for k, v in e.items() if k not in ("stage", "ts")}
            print(f"  [{stage}] {json.dumps(extra, ensure_ascii=False)[:250]}")
