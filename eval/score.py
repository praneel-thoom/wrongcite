"""Recomputes the round three tables from scores-round3.jsonl. Run: python eval/score.py"""
import json
from pathlib import Path

GROUPS = {
    "real": "Real citations flagged",
    "far": "Unrelated papers caught",
    "author": "Same-author papers caught",
    "near": "Same-paper swaps caught",
}
METHODS = {"new": 0.5, "old": 0.265, "nomic": 0.629, "minilm": 0.1803}

rows = [json.loads(line) for line in (Path(__file__).parent / "scores-round3.jsonl").open()]


def table(cutoffs):
    for method, cutoff in cutoffs.items():
        print(method)
        for group, name in GROUPS.items():
            scores = [r[method] for r in rows if r["group"] == group]
            flagged = sum(s < cutoff for s in scores)
            print(f"  {name}: {flagged} of {len(scores)} ({flagged / len(scores):.0%})")


print("At the cutoffs fixed before the test\n")
table(METHODS)

print("\nAt the same false flag rate: each cutoff moved so 6 real citations are flagged\n")
table({m: sorted(r[m] for r in rows if r["group"] == "real")[6] for m in METHODS})
