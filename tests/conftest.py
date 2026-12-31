import pymupdf
import pytest

from wrongcite.judge import Judge
from wrongcite.lookup import Source


def make_pdf(body: list[str], references: list[str]) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    y = 60
    for line in body:
        page.insert_text((50, y), line, fontsize=10)
        y += 14
    page.insert_text((50, y + 10), "References", fontsize=12)
    y += 30
    for line in references:
        page.insert_text((50, y), line, fontsize=9)
        y += 12
    return doc.tobytes()


REFERENCES = [f"[{n}] Ann Author{n}. Paper about topic number {word}. In Proc. Somewhere, 2024."
              for n, word in enumerate("zero one two three four five six seven".split()) if n]


@pytest.fixture
def pdf():
    body = [f"We follow the earlier work on topic {n} in all of our tests [{n}]." for n in range(1, 8)]
    return make_pdf(body, REFERENCES)


class FakeFinder:
    def __init__(self):
        self.calls = []

    def prefetch(self, references):
        pass

    def find(self, reference):
        self.calls.append(reference)
        if "number seven" in reference:
            return Source("not_found")
        return Source("found", reference[:60], "An abstract.", "https://example.org/x", "arxiv")


class FakeJudge(Judge):
    def __init__(self, scores=None, fail_at=None):
        self.calls, self.scores, self.fail_at = [], scores or {}, fail_at

    def fit(self, sentence, before, title, abstract):
        if self.fail_at is not None and len(self.calls) >= self.fail_at:
            raise KeyboardInterrupt  # stands in for the process being killed
        self.calls.append(sentence)
        return next((v for k, v in self.scores.items() if k in sentence), 0.9)


@pytest.fixture
def finder():
    return FakeFinder()
