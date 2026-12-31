"""Finds a cited paper's title and abstract in arXiv, Crossref and OpenAlex.

A lookup ends in one of these states:
  found         a paper with this title exists
  id_mismatch   the reference's arXiv ID belongs to a different paper
  not_found     every source answered and none had it
  unavailable   at least one source failed, so "not found" can't be claimed
"""
from __future__ import annotations

import difflib
import hashlib
import html
import json
import re
import threading
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from pathlib import Path

import httpx

from . import config
from .pdf import first_author, fold, title_of

_ARXIV_ID = re.compile(r"(?:arXiv[:\s.]*|abs/|pdf/)(\d{4}\.\d{4,5})", re.I)
_ATOM = "{http://www.w3.org/2005/Atom}"


@dataclass
class Source:
    state: str
    title: str = ""
    abstract: str = ""
    url: str = ""
    via: str = ""
    note: str = ""


@dataclass
class _Record:
    title: str
    authors: list[str]
    abstract: str
    url: str


class SourceDown(Exception):
    pass


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", fold(text)).strip()


def _similar(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, _plain(a), _plain(b)).ratio()


def _has_author(record: _Record, surname: str) -> bool:
    return bool(surname) and any(surname in _plain(a) for a in record.authors)


class _Throttle:
    """Keeps requests to one host at least `gap` seconds apart."""

    def __init__(self, gap: float):
        self.gap, self.last, self.lock = gap, 0.0, threading.Lock()

    def __enter__(self):
        self.lock.acquire()
        time.sleep(max(0.0, self.last + self.gap - time.monotonic()))

    def __exit__(self, *_):
        self.last = time.monotonic()
        self.lock.release()


class Finder:
    def __init__(self, client: httpx.Client | None = None, cache_dir: Path | None = None,
                 sources: list[str] | None = None, throttle: bool = True, retries: int = 4):
        agent = "wrongcite/0.1"
        if config.CONTACT_EMAIL:
            agent += f" (mailto:{config.CONTACT_EMAIL})"
        self.client = client or httpx.Client(
            timeout=30, follow_redirects=True, headers={"User-Agent": agent}
        )
        self.cache_dir = cache_dir
        self.sources = config.SOURCES if sources is None else sources
        self.retries = retries
        self.patient = throttle
        # arXiv asks for one request every three seconds.
        gaps = {"arxiv": 3.0, "crossref": 0.25, "openalex": 0.15}
        self.by_id: dict[str, _Record] = {}
        self.resting: dict[str, float] = {}  # sources to leave alone, and until when
        self.throttles = {k: _Throttle(v if throttle else 0.0) for k, v in gaps.items()}

    def find(self, reference: str) -> Source:
        path = None
        if self.cache_dir:
            key = json.dumps([self.sources, reference])
            path = self.cache_dir / f"{hashlib.sha256(key.encode()).hexdigest()}.json"
            if path.exists():
                return Source(**json.loads(path.read_text()))
        source = self._find(reference)
        if path and source.state != "unavailable":
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            temp = path.with_suffix(f".{threading.get_ident()}.tmp")
            temp.write_text(json.dumps(asdict(source)))
            temp.replace(path)
        return source

    def prefetch(self, references: list[str]) -> None:
        """Gets every listed arXiv ID in one request instead of one each."""
        ids = {m[1] for r in references if (m := _ARXIV_ID.search(r))} - set(self.by_id)
        if len(ids) < 2 or "arxiv" not in self.sources:
            return
        try:
            for record in self._arxiv({"id_list": ",".join(sorted(ids)), "max_results": len(ids)}):
                self.by_id[record.url.rsplit("/", 1)[-1]] = record
        except SourceDown:
            pass  # each lookup will try for itself

    def _find(self, reference: str) -> Source:
        title = title_of(reference)
        surname = _plain(first_author(reference)).split()[-1:]
        surname = surname[0] if surname else ""
        down, wrong_id, partial = False, None, None

        listed = _ARXIV_ID.search(reference)
        if listed and "arxiv" in self.sources:
            try:
                known = self.by_id.get(listed[1])
                for r in [known] if known else self._arxiv({"id_list": listed[1]}):
                    same = (_plain(r.title)[:40] in _plain(reference)
                            or _similar(r.title, title) > 0.8)
                    if same:
                        return Source("found", r.title, r.abstract, r.url, "arxiv")
                    if _has_author(r, surname):  # papers get renamed between versions
                        return Source("found", r.title, r.abstract, r.url, "arxiv",
                                      "The paper at this arXiv ID now has a different title.")
                    wrong_id = r
            except SourceDown:
                down = True

        if len(_plain(title).split()) >= 2:
            for name in self.sources:
                try:
                    records = getattr(self, f"_search_{name}")(title)
                except SourceDown:
                    down = True
                    continue
                for r in records:
                    if _similar(r.title, title) < 0.9 or not _has_author(r, surname):
                        continue
                    if r.abstract:
                        note = "The arXiv ID in the reference belongs to a different paper." if wrong_id else ""
                        return Source("found", r.title, r.abstract, r.url, name, note)
                    partial = partial or Source("found", r.title, "", r.url, name)
        if partial:
            return partial
        if wrong_id:
            return Source("id_mismatch", wrong_id.title, "", wrong_id.url, "arxiv",
                          "The arXiv ID in the reference belongs to a different paper.")
        return Source("unavailable" if down else "not_found")

    def _get(self, host: str, url: str, params: dict) -> httpx.Response:
        if time.monotonic() < self.resting.get(host, 0):
            raise SourceDown(host)
        for attempt in range(self.retries):
            wait = 4 * (attempt + 1)
            with self.throttles[host]:
                try:
                    response = self.client.get(url, params=params)
                except httpx.HTTPError:
                    response = None
                if response is not None and response.status_code == 429:
                    # Hold the lock while waiting, so other tasks slow down too.
                    asked = response.headers.get("retry-after", "")
                    wait = 0
                    if attempt + 1 < self.retries:
                        self._sleep(min(int(asked), 120) if asked.isdigit() else 20 * 2 ** attempt)
            if response is not None and response.status_code == 200:
                return response
            if response is not None and response.status_code not in (429, 500, 502, 503, 504):
                raise SourceDown(host)
            if attempt + 1 < self.retries:
                self._sleep(wait)
        # Every attempt failed, so don't make each reference wait for it.
        self.resting[host] = time.monotonic() + 120
        raise SourceDown(host)

    def _sleep(self, seconds: float):
        if self.patient:
            time.sleep(seconds)

    def _arxiv(self, params: dict) -> list[_Record]:
        text = self._get("arxiv", "https://export.arxiv.org/api/query", params).text
        try:
            root = ET.fromstring(text)
        except ET.ParseError as e:
            raise SourceDown("arxiv") from e
        records = []
        for entry in root.iter(f"{_ATOM}entry"):
            get = lambda tag: " ".join((entry.findtext(f"{_ATOM}{tag}") or "").split())
            if "/abs/" in get("id"):
                records.append(_Record(
                    get("title"),
                    [a.findtext(f"{_ATOM}name") or "" for a in entry.iter(f"{_ATOM}author")],
                    get("summary"),
                    re.sub(r"v\d+$", "", get("id")).replace("http:", "https:"),
                ))
        return records

    def _search_arxiv(self, title: str) -> list[_Record]:
        words = _plain(title).split()
        search = lambda n: self._arxiv({"search_query": f'ti:"{" ".join(words[:n])}"', "max_results": 5})
        # A word broken across lines late in the title spoils an exact search,
        # so try again with the opening words. _find still compares full titles.
        return search(14) or (search(6) if len(words) > 7 else [])

    def _json(self, host: str, url: str, params: dict) -> dict:
        try:
            return self._get(host, url, params).json()
        except ValueError as e:
            raise SourceDown(host) from e

    def _search_crossref(self, title: str) -> list[_Record]:
        params = {"query.bibliographic": title, "rows": 3,
                  "select": "title,author,abstract,DOI"}
        if config.CONTACT_EMAIL:
            params["mailto"] = config.CONTACT_EMAIL
        items = self._json("crossref", "https://api.crossref.org/works", params)
        return [
            _Record(
                html.unescape((w.get("title") or [""])[0]),
                [f"{a.get('given', '')} {a.get('family', a.get('name', ''))}" for a in w.get("author", [])],
                _strip_tags(w.get("abstract", "")),
                f"https://doi.org/{w['DOI']}" if w.get("DOI") else "",
            )
            for w in items.get("message", {}).get("items", [])
        ]

    def _search_openalex(self, title: str) -> list[_Record]:
        params = {"search": _plain(title), "per-page": 3,
                  "select": "id,doi,title,authorships,abstract_inverted_index"}
        if config.OPENALEX_KEY:
            params["api_key"] = config.OPENALEX_KEY
        items = self._json("openalex", "https://api.openalex.org/works", params)
        return [
            _Record(
                w.get("title") or "",
                [(a.get("author") or {}).get("display_name") or "" for a in w.get("authorships") or []],
                _from_index(w.get("abstract_inverted_index")),
                w.get("doi") or w.get("id") or "",
            )
            for w in items.get("results", [])
        ]


def _strip_tags(text: str) -> str:
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).split())
    return re.sub(r"^Abstract\s+", "", text)


def _from_index(index: dict | None) -> str:
    """OpenAlex stores abstracts as {word: [positions]}."""
    words = sorted((at, word) for word, places in (index or {}).items() for at in places)
    return " ".join(word for _, word in words)
