"""wrongcite serve | wrongcite check paper.pdf"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from . import config, graph
from .judge import Judge, ModelDown
from .lookup import Finder
from .pdf import UnreadablePaper

_LABELS = {
    "check": "WORTH A LOOK", "id_mismatch": "CHECK THE ARXIV ID", "not_found": "PAPER NOT FOUND",
    "unavailable": "LOOKUP FAILED", "no_abstract": "NO ABSTRACT",
}


def check(path: Path, as_json: bool) -> int:
    finder = Finder(cache_dir=config.DATA_DIR / "lookups")
    settings = json.dumps([config.MODEL, config.MAX_CITATIONS, config.SOURCES])
    try:
        # The same file always gets the same run ID, so running the command
        # again after a crash continues the earlier run.
        run_id = hashlib.sha256(path.read_bytes() + settings.encode()).hexdigest()
        step = lambda kind, key: print(f"{kind} {key}", file=sys.stderr, flush=True)
        built = graph.build(finder, Judge(), step)
        with graph.checkpoints(config.DATA_DIR / "checkpoints.db") as saver:
            report = graph.run(built, saver, run_id, str(path))
            saver.delete_thread(run_id)
    except (OSError, UnreadablePaper, ModelDown) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    if as_json:
        print(json.dumps(report, indent=2))
        return 0
    for row in report["rows"]:
        if row["verdict"] in _LABELS:
            print(f"\n{_LABELS[row['verdict']]}\n  {row['sentence'][:300]}\n  -> {row['title'] or row['reference'][:200]}")
    fits = sum(r["verdict"] == "fits" for r in report["rows"])
    print(f"\n{fits} of {len(report['rows'])} citations look like they fit.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="wrongcite", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("check", help="check one PDF")
    one.add_argument("pdf", type=Path)
    one.add_argument("--json", action="store_true", dest="as_json")
    serve = commands.add_parser("serve", help="start the website")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if args.command == "check":
        sys.exit(check(args.pdf, args.as_json))
    import uvicorn

    from .app import create_app
    uvicorn.run(create_app(), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
