"""The run, as a LangGraph graph.

    read -> look up (one task per reference) -> pick -> judge (one task per
    citation) -> report

Each finished task is written to SQLite straight away, so a run that is killed
continues from the tasks it hadn't finished.
"""
from __future__ import annotations

import operator
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Callable, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy, Send

from . import config
from .judge import Judge, ModelDown
from .lookup import Finder
from .pdf import read_paper


class State(TypedDict, total=False):
    path: str
    references: dict
    citations: list
    skipped: int
    sources: Annotated[dict, operator.or_]
    fits: Annotated[dict, operator.or_]
    report: dict


def choose(citations: list[dict], limit: int) -> list[dict]:
    """Covers every reference once before checking any of them twice."""
    seen: dict[str, int] = {}
    ranked = []
    for at, c in enumerate(citations):
        seen[c["ref"]] = seen.get(c["ref"], 0) + 1
        ranked.append((seen[c["ref"]], at, c))
    kept = sorted(ranked, key=lambda r: r[:2])[:limit]
    return [c for _, _, c in sorted(kept, key=lambda r: r[1])]


def verdict(source: dict, fit: float | None) -> str:
    if source["state"] != "found":
        return source["state"]
    if fit is None:
        return "no_abstract"
    return "check" if fit < config.THRESHOLD else "fits"


def build(finder: Finder, judge: Judge, on_step: Callable[[str, str], None] = lambda *_: None):
    working = threading.Semaphore(config.CONCURRENCY)

    def read(state: State):
        paper = read_paper(state["path"], config.MAX_PAGES)
        everything = [asdict(c) for c in paper.citations]
        kept = choose(everything, config.MAX_CITATIONS)
        cited = {c["ref"] for c in kept}
        references = {k: v for k, v in paper.references.items() if k in cited}
        on_step("citations", str(len(kept)))
        on_step("references", str(len(references)))
        finder.prefetch(list(references.values()))
        return {
            "references": references,
            "citations": kept,
            "skipped": len(everything) - len(kept),
        }

    def each_reference(state: State):
        return [Send("look_up", {"ref": k, "text": v}) for k, v in state["references"].items()]

    def look_up(task: dict):
        with working:
            source = asdict(finder.find(task["text"]))
        on_step("looked_up", task["ref"])
        return {"sources": {task["ref"]: source}}

    def pick(state: State):
        ready = sum(bool(state["sources"][c["ref"]]["abstract"]) for c in state["citations"])
        on_step("to_judge", str(ready))
        return {}

    def each_citation(state: State):
        sends = [
            Send("judge", {"at": at, "citation": c, "source": state["sources"][c["ref"]]})
            for at, c in enumerate(state["citations"])
            if state["sources"][c["ref"]]["abstract"]
        ]
        return sends or "report"

    def judge_one(task: dict):
        c, s = task["citation"], task["source"]
        with working:
            fit = judge.fit(c["sentence"], c["before"], s["title"], s["abstract"])
        on_step("judged", str(task["at"]))
        return {"fits": {str(task["at"]): fit}}

    def report(state: State):
        fits = state.get("fits", {})
        rows = []
        for at, c in enumerate(state["citations"]):
            source, fit = state["sources"][c["ref"]], fits.get(str(at))
            rows.append({
                "ref": c["ref"], "sentence": c["sentence"],
                "reference": state["references"][c["ref"]],
                "verdict": verdict(source, fit), "fit": fit,
                "title": source["title"], "url": source["url"], "note": source["note"],
            })
        return {"report": {"rows": rows, "skipped": state["skipped"]}}

    again = RetryPolicy(max_attempts=3, initial_interval=2.0, retry_on=ModelDown)
    g = StateGraph(State)
    g.add_node("read", read)
    g.add_node("look_up", look_up)
    g.add_node("pick", pick)
    g.add_node("judge", judge_one, retry_policy=again)
    g.add_node("report", report)
    g.add_edge(START, "read")
    g.add_conditional_edges("read", each_reference, ["look_up"])
    g.add_edge("look_up", "pick")
    g.add_conditional_edges("pick", each_citation, ["judge", "report"])
    g.add_edge("judge", "report")
    g.add_edge("report", END)
    return g


@contextmanager
def checkpoints(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, check_same_thread=False)
    connection.execute("PRAGMA journal_mode=WAL")
    try:
        yield SqliteSaver(connection)
    finally:
        connection.close()


def run(graph: StateGraph, saver: SqliteSaver, run_id: str, path: str) -> dict:
    """Starts a run, or continues it if this run_id was interrupted."""
    app = graph.compile(checkpointer=saver)
    # LangGraph saves finished tasks from the same thread pool that runs them.
    # With a small pool, saves queue behind every waiting task and a kill loses
    # them all. So the pool is larger than the number of tasks, and the
    # semaphore in build() limits how many do real work at once.
    threads = config.MAX_CITATIONS + 8
    settings = {"configurable": {"thread_id": run_id}, "max_concurrency": threads}
    earlier = app.get_state(settings)
    if earlier.values.get("report"):
        return earlier.values["report"]
    start = None if earlier.next else {"path": path}
    return app.invoke(start, settings, durability="sync")["report"]
