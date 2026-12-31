import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from conftest import FakeJudge

from wrongcite import config, graph
from wrongcite.judge import Judge, ModelDown


def run(tmp_path, pdf, finder, judge):
    path = tmp_path / "a.pdf"
    path.write_bytes(pdf)
    with graph.checkpoints(tmp_path / "c.db") as saver:
        return graph.run(graph.build(finder, judge), saver, "one", str(path))


def test_verdicts(tmp_path, pdf, finder):
    report = run(tmp_path, pdf, finder, FakeJudge({"topic 3": 0.1}))
    got = {r["ref"]: r["verdict"] for r in report["rows"]}
    assert got == {"1": "fits", "2": "fits", "3": "check", "4": "fits", "5": "fits", "6": "fits", "7": "not_found"}


def test_a_killed_run_continues(tmp_path, pdf, finder, monkeypatch):
    monkeypatch.setattr(config, "CONCURRENCY", 1)
    first = FakeJudge(fail_at=3)
    with pytest.raises(KeyboardInterrupt):
        run(tmp_path, pdf, finder, first)
    second = FakeJudge()
    report = run(tmp_path, pdf, finder, second)
    assert len(report["rows"]) == 7
    assert len(finder.calls) == 7  # no paper was looked up twice
    assert len(first.calls) == 3 and len(second.calls) == 3
    assert not set(first.calls) & set(second.calls)  # no citation was judged twice


def test_limit_covers_every_reference_first():
    citations = [{"ref": r} for r in "aaabac"]
    assert [c["ref"] for c in graph.choose(citations, 3)] == ["a", "b", "c"]
    assert [c["ref"] for c in graph.choose(citations, 4)] == ["a", "a", "b", "c"]


def reply(tokens):
    top = [{"token": t, "logprob": p} for t, p in tokens]
    return httpx.Client(base_url="http://model", transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"logprobs": [{"top_logprobs": top}]})))


def test_judge_reads_the_yes_probability():
    assert Judge(reply([("Yes", -0.105), ("No", -2.303)])).fit("s", "b", "t", "a") == pytest.approx(0.9, abs=0.01)


def test_judge_refuses_an_unusable_answer():
    with pytest.raises(ModelDown):
        Judge(reply([("Maybe", -0.1)])).fit("s", "b", "t", "a")


def test_report_is_plain_json(tmp_path, pdf, finder):
    json.dumps(run(tmp_path, pdf, finder, FakeJudge()))


WORKER = """
import sys, time
from pathlib import Path
from conftest import FakeFinder, FakeJudge
from wrongcite import graph

folder = Path(sys.argv[1])

class Slow(FakeJudge):
    def fit(self, sentence, *rest):
        time.sleep(0.3)
        with open(folder / "judged", "a") as f:
            f.write(sentence + "\\n")
        return 0.9

with graph.checkpoints(folder / "c.db") as saver:
    report = graph.run(graph.build(FakeFinder(), Slow()), saver, "one", str(folder / "a.pdf"))
print(len(report["rows"]))
"""


def test_finished_work_survives_a_hard_kill(tmp_path, pdf):
    """SIGKILL gives the process no chance to save anything on the way out."""
    (tmp_path / "a.pdf").write_bytes(pdf)
    here = Path(__file__).parent
    env = {**os.environ, "WRONGCITE_CONCURRENCY": "1",
           "PYTHONPATH": f"{here}{os.pathsep}{here.parent / 'src'}"}
    command = [sys.executable, "-c", WORKER, str(tmp_path)]
    judged = tmp_path / "judged"
    process = subprocess.Popen(command, env=env)
    deadline = time.time() + 30
    while time.time() < deadline and (not judged.exists() or len(judged.read_text().splitlines()) < 3):
        time.sleep(0.02)
    time.sleep(0.1)
    process.kill()
    process.wait()
    done = judged.read_text().splitlines()
    assert 3 <= len(done) < 6
    again = subprocess.run(command, env=env, capture_output=True, text=True, timeout=60)
    assert again.stdout.strip() == "7"
    assert len(judged.read_text().splitlines()) == 6  # nothing was judged twice
