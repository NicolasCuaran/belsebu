import json
import sys

sys.stdout.reconfigure(encoding="utf-8")
data = json.load(open(
    r"setup\training-reports\20260517-180728\results.json",
    encoding="utf-8",
))
ss = [r for r in data if r["id"] == "screenshot"][0]
print(f"transcript: {ss['transcript']!r}")
print(f"outcome: {ss.get('outcome')}")
print(f"event_count: {ss['event_count']}")
print("---events---")
print(json.dumps(ss["events"], ensure_ascii=False, indent=2)[:3500])
