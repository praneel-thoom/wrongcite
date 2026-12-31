"""Reads a paper: its reference list and the sentences that cite each entry.

Handles numeric citations ([3], [2, 5-7]) and author-year citations
((Smith et al., 2024), Smith et al. (2024)).
"""
from __future__ import annotations

import collections
import re
import unicodedata
from dataclasses import dataclass, field

import pymupdf


class UnreadablePaper(ValueError):
    """The PDF can't be checked. The message is safe to show to a user."""


@dataclass
class Line:
    page: int
    x: float
    y: float
    x_end: float
    text: str
    size: float
    page_width: float

    @property
    def column(self):
        return self.page, self.x > self.page_width * 0.48


@dataclass
class Citation:
    ref: str
    sentence: str  # the checked citation is marked [CIT], others are removed
    before: str


@dataclass
class Paper:
    style: str
    references: dict[str, str]
    citations: list[Citation] = field(default_factory=list)


_CLEAN = str.maketrans({
    "\u00ad": "", "\u2019": "'", "\u2018": "'", "\u2013": "-", "\u2014": "-",
    "\u201c": '"', "\u201d": '"', "\u02d8": "", "\u00b4": "", "\u00a8": "", "\u2217": "",
})
_REFERENCES = re.compile(r"(\d+\.?\s*)?(references|bibliography)")
_AFTER_REFERENCES = re.compile(
    r"(appendix|appendices|supplementary|neurips paper checklist|checklist)\b"
)
_NAME_FIRST = re.compile(r"[^\W\d_][\w'\-]*(?: [\w'\-]+){0,3}, (?:[A-Z]\.|[A-Z][a-z]+[;,. ])")
_YEAR = r"(?:19|20)\d\d"


def fold(text: str) -> str:
    """Lower case without accents."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def read_lines(path, max_pages: int | None = None) -> list[Line]:
    try:
        doc = pymupdf.open(path, filetype="pdf")
    except Exception as e:
        raise UnreadablePaper("This file isn't a readable PDF.") from e
    with doc:
        if doc.needs_pass:
            raise UnreadablePaper("This PDF is password protected.")
        if max_pages and doc.page_count > max_pages:
            raise UnreadablePaper(f"This PDF has {doc.page_count} pages. The limit is {max_pages}.")
        lines: list[Line] = []
        for number, page in enumerate(doc):
            for block in page.get_text("dict")["blocks"]:
                for raw in block.get("lines", []):
                    text = "".join(s["text"] for s in raw["spans"]).translate(_CLEAN).strip()
                    if not text or abs(raw["dir"][0]) < 0.9:  # skip rotated margin text
                        continue
                    x0, y0, x1, _ = raw["bbox"]
                    size = max(s["size"] for s in raw["spans"])
                    last = lines[-1] if lines else None
                    if last and last.page == number and abs(last.y - y0) < 3 and 0 <= x0 - last.x_end < 25:
                        last.text += " " + text
                        last.x_end = x1
                    else:
                        lines.append(Line(number, x0, y0, x1, text, size, page.rect.width))
    return lines


def join(parts) -> str:
    """Joins lines and undoes end-of-line hyphenation."""
    out = ""
    for part in parts:
        if out.endswith("-") and part[:1].islower():
            out = out[:-1] + part
        elif out.endswith("-"):
            out += part
        else:
            out += (" " if out else "") + part
    return re.sub(r"\s+", " ", out)


def _references_at(lines: list[Line]) -> int:
    found = [i for i, line in enumerate(lines) if _REFERENCES.fullmatch(line.text.lower())]
    if not found:
        raise UnreadablePaper(
            "I couldn't find a reference list. Scanned PDFs and papers without a "
            "'References' heading aren't supported."
        )
    return found[-1]


def read_references(lines: list[Line]) -> tuple[str, dict[str, str]]:
    at = _references_at(lines)
    heading, rest = lines[at], lines[at + 1:]
    for i, line in enumerate(rest):
        new_section = line.size >= heading.size - 0.3 and re.match(r"[A-Z]\.?\s+[A-Z]", line.text)
        if i > 10 and (_AFTER_REFERENCES.match(line.text.lower()) or new_section):
            rest = rest[:i]
            break
    rest = [l for l in rest if not re.fullmatch(r"\d{1,3}", l.text) and l.text != "Preprint"]

    if sum(bool(re.match(r"\[\d+\]", l.text)) for l in rest) > 5:
        entries: list[tuple[str, list[str]]] = []
        for line in rest:
            m = re.match(r"\[(\d+)\]\s*(.*)", line.text)
            if m:
                entries.append((m[1], [m[2]]))
            elif entries:
                entries[-1][1].append(line.text)
        return "numeric", {key: join(parts) for key, parts in entries}

    # Without numbers, an entry starts at the left edge of its column.
    edge: dict = {}
    for line in rest:
        edge[line.column] = min(edge.get(line.column, line.x), line.x)
    at_edge = [line.x < edge[line.column] + 4 for line in rest]
    # Some styles (AAAI) don't indent the rest of an entry. There, an entry
    # starts with "Surname, A." after a line that ends in a full stop.
    flat = sum(at_edge) > 0.85 * len(rest)
    blocks: list[list[str]] = []
    for i, line in enumerate(rest):
        starts = at_edge[i]
        if flat and blocks:
            starts = rest[i - 1].text.endswith(".") and bool(_NAME_FIRST.match(line.text))
        if starts:
            blocks.append([line.text])
        elif blocks:
            blocks[-1].append(line.text)
    return "author-year", {str(i): join(parts) for i, parts in enumerate(blocks)}


def title_of(reference: str) -> str:
    ref = re.sub(r"\bet al\.", "et al", reference)
    quoted = re.search(r'"(.{12,300}?)[,.?]?"', ref)
    if quoted and quoted.start() > 4:  # Authors, "Title," venue
        return quoted[1].strip(" .,")
    year_first = re.search(r"\.\s+" + _YEAR + r"[a-z]?\.\s+(.*)", ref)
    if year_first and year_first.start() < len(ref) * 0.75:  # Authors. 2024. Title. Venue
        title = re.split(r"(?<=[^A-Z\s][^A-Z\s])[.?!]\s+(?=[A-Z])", year_first[1])[0]
    else:  # Authors. Title. Venue, 2024
        parts = re.split(
            r"(?<=[a-z\)][a-z\)\'])\.\s+|(?<=\s[A-Z][a-z])\.\s+(?=[A-Z])"  # "Li." ends a name, "L." doesn't
            r"|(?<=et al)\s(?=[A-Z])|(?<=et al)\.\s+", ref
        )
        title = parts[1] if len(parts) > 1 else ref
        title = re.split(r"\?\s+(?=In |arXiv|Ad)", title)[0]
    return re.sub(r"\s+", " ", title).strip(" .")


def first_author(reference: str) -> str:
    words = re.split(r",| and | et al|(?<=[a-z][a-z])\.\s|(?<=\s[A-Z][a-z])\.\s", reference)[0].strip(" .").split()
    return words[-1] if words else ""


def years_of(reference: str) -> set[str]:
    text = re.sub(r"arXiv:\S+|\d{4}\.\d{4,5}|pages? \S+|pp\. \S+", "", reference)
    return set(re.findall(r"\b(" + _YEAR + r")[a-z]?\b", text))


def body_text(lines: list[Line]) -> str:
    before = lines[:_references_at(lines)]
    sizes = collections.Counter()
    for line in before:
        sizes[round(line.size, 1)] += len(line.text)
    if not sizes:
        raise UnreadablePaper("I couldn't find any text before the reference list.")
    main = sizes.most_common(1)[0][0]
    return join(l.text for l in before if abs(l.size - main) < 0.6 and len(l.text) > 12)


def split_sentences(text: str) -> list[str]:
    dot = "\u2024"
    text = re.sub(
        r"\b(et al|e\.g|i\.e|cf|Fig|Figs|Eq|Sec|vs|resp|Tab)\.",
        lambda m: m[0].replace(".", dot), text,
    )
    return [s.replace(dot, ".") for s in re.split(r'(?<=[.!?])\s+(?=[A-Z"(])', text)]


_NUMERIC = re.compile(r"\[(\d+(?:\s*[-,]\s*\d+)*)\]")
_AUTHOR_YEAR = re.compile(
    r"([A-Z][\w'\-\u00c0-\u024f]*(?:\s(?!et\b|and\b)[A-Z][\w'\-]*)*)"
    r"(?:\s+et al\.?|\s*(?:&|and)\s+[A-Z][\w'\-]+)?,?\s*\(?(" + _YEAR + r")([a-z]?)"
)


def _tidy(text: str) -> str:
    """Removes the stray commas that dropped citations leave behind."""
    text = re.sub(r",\s*(?=\[CIT\])", " ", " ".join(text.split()))
    text = re.sub(r"(\s*,)+(\s*,)", ",", text)
    return re.sub(r"\s+([,.;)])", r"\1", text)


def _numeric_citations(sentences, references):
    for i, sentence in enumerate(sentences):
        spans: dict[str, list] = {}
        for m in _NUMERIC.finditer(sentence):
            if "0" in re.split(r"[\s,-]+", m[1]):
                continue  # an interval such as [0, 1], not a citation
            for part in m[1].split(","):
                ends = [int(n) for n in part.split("-")]
                if ends[-1] - ends[0] > 50:
                    continue
                for n in range(ends[0], ends[-1] + 1):
                    spans.setdefault(str(n), []).append(m.span())
        for ref, at in spans.items():
            if ref in references:
                text = _NUMERIC.sub(lambda m: "[CIT]" if m.span() in at else "", sentence)
                before = _NUMERIC.sub("", sentences[i - 1])[-300:] if i else ""
                yield Citation(ref, _tidy(text), _tidy(before))


def _author_year_citations(sentences, references):
    index = collections.defaultdict(list)
    for key, ref in references.items():
        for year in years_of(ref):
            index[fold(first_author(ref)), year].append(key)
    for i, sentence in enumerate(sentences):
        hits = []
        for m in _AUTHOR_YEAR.finditer(sentence):
            surname = fold(m[1]).split()[-1]
            keys = index.get((surname, m[2]))
            if keys:
                letter = ord(m[3]) - 97 if m[3] else 0
                hits.append((m.span(), keys[letter] if letter < len(keys) else keys[0]))
        for ref in dict.fromkeys(key for _, key in hits):
            text, at = "", 0
            for (start, end), key in hits:
                text += sentence[at:start] + ("[CIT]" if key == ref else "")
                at = end
            text += sentence[at:]
            text = re.sub(r"\(\s*[;,\s]*\)", "", re.sub(r"(;\s*)+;", ";", text))
            text = re.sub(r"\(([;\s]*)\[CIT\]([;\s]*)\)?", "([CIT])", text)
            yield Citation(ref, " ".join(text.split()), sentences[i - 1][-300:] if i else "")


def read_paper(path, max_pages: int | None = None) -> Paper:
    lines = read_lines(path, max_pages)
    style, references = read_references(lines)
    sentences = split_sentences(body_text(lines))
    find = _numeric_citations if style == "numeric" else _author_year_citations
    citations = [c for c in find(sentences, references) if len(c.sentence.split()) >= 6]
    if not citations:
        raise UnreadablePaper(
            "I found a reference list but couldn't match any citations to it. "
            "Superscript citation numbers aren't supported yet."
        )
    return Paper(style, references, citations)
