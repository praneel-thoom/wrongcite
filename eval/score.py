"""Recomputes the round two table from scores.jsonl. Run: python eval/score.py"""
import json
import statistics
from pathlib import Path

THRESHOLD = 0.265
NAMES = {
    "real": "Real citations flagged",
    "far": "Unrelated papers flagged",
    "near": "Same-paper swaps flagged",
}

rows = [json.loads(line) for line in (Path(__file__).parent / "scores.jsonl").open()]
for group, name in NAMES.items():
    scores = [r["p"] for r in rows if r["group"] == group]
    flagged = sum(p < THRESHOLD for p in scores)
    print(f"{name}: {flagged} of {len(scores)} ({flagged / len(scores):.0%})")
print(f"Median seconds per citation: {statistics.median(r['sec'] for r in rows):.1f}")
