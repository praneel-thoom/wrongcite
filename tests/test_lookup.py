import httpx

from wrongcite.lookup import Finder

REF = "Ann Smith and Bo Li. A very good paper about trees. In Proc. X, 2024."


def atom(*entries):
    body = "".join(
        f"<entry><id>http://arxiv.org/abs/{i}v2</id><title>{t}</title><summary>{s}</summary>"
        f"<author><name>{a}</name></author></entry>" for i, t, s, a in entries)
    return f'<feed xmlns="http://www.w3.org/2005/Atom">{body}</feed>'


def finder(handler, sources=("arxiv", "crossref", "openalex"), **kw):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return Finder(client, sources=list(sources), throttle=False, **kw)


GOOD = ("2401.00001", "A Very Good Paper About Trees", "We study trees.", "Ann Smith")
OTHER = ("2401.00002", "Something Else Entirely", "Not trees.", "Cy Diaz")


def test_found_on_arxiv():
    s = finder(lambda r: httpx.Response(200, text=atom(GOOD))).find(REF)
    assert (s.state, s.via, s.abstract) == ("found", "arxiv", "We study trees.")
    assert s.url == "https://arxiv.org/abs/2401.00001"


def test_same_title_by_someone_else_is_not_a_match():
    wrong = GOOD[:3] + ("Cy Diaz",)
    assert finder(lambda r: httpx.Response(200, text=atom(wrong)), ["arxiv"]).find(REF).state == "not_found"


def test_id_of_another_paper():
    def handler(r):
        return httpx.Response(200, text=atom(OTHER) if "id_list" in r.url.params else atom())
    s = finder(handler, ["arxiv"]).find(REF + " arXiv:2401.00002")
    assert (s.state, s.title) == ("id_mismatch", "Something Else Entirely")


def test_renamed_paper_by_same_author_is_found():
    renamed = OTHER[:3] + ("Ann Smith",)
    s = finder(lambda r: httpx.Response(200, text=atom(renamed)), ["arxiv"]).find(REF + " arXiv:2401.00002")
    assert s.state == "found" and s.note


def test_a_failed_source_is_never_reported_as_not_found():
    def handler(r):
        return httpx.Response(503) if "crossref" in r.url.host else httpx.Response(200, text=atom())
    assert finder(handler, ["arxiv", "crossref"]).find(REF).state == "unavailable"


def test_falls_through_to_openalex_for_an_abstract():
    def handler(r):
        if "arxiv" in r.url.host:
            return httpx.Response(200, text=atom())
        if "crossref" in r.url.host:
            return httpx.Response(200, json={"message": {"items": [
                {"title": [GOOD[1]], "author": [{"given": "Ann", "family": "Smith"}], "DOI": "10.1/x"}]}})
        return httpx.Response(200, json={"results": [{
            "title": GOOD[1], "doi": "https://doi.org/10.1/x",
            "authorships": [{"author": {"display_name": "Ann Smith"}}],
            "abstract_inverted_index": {"trees": [2], "We": [0], "study": [1]}}]})
    s = finder(handler).find(REF)
    assert (s.state, s.via, s.abstract) == ("found", "openalex", "We study trees")


def test_cache_keeps_answers_but_not_failures(tmp_path):
    calls = []

    def handler(r):
        calls.append(1)
        return httpx.Response(403) if len(calls) == 1 else httpx.Response(200, text=atom(GOOD))
    f = finder(handler, ["arxiv"], cache_dir=tmp_path)
    assert f.find(REF).state == "unavailable"
    assert f.find(REF).state == "found"
    assert f.find(REF).state == "found" and len(calls) == 2


def test_broken_word_in_a_long_title():
    full = ("2401.3", "Camera Control Two for Long Video Scenes With Camera-Controlled Models", "Abc.", "Ann Smith")

    def handler(r):
        q = r.url.params["search_query"]
        return httpx.Response(200, text=atom(full) if "cameracontrolled" not in q else atom())
    ref = "Ann Smith. Camera control two for long video scenes with cameracontrolled models. In X, 2025."
    assert finder(handler, ["arxiv"]).find(ref).state == "found"


def test_a_dead_source_is_left_alone_for_a_while():
    calls = []

    def handler(r):
        calls.append(1)
        return httpx.Response(503)
    f = finder(handler, ["arxiv"])
    f.find(REF)
    f.find(REF)
    assert len(calls) == 4


def test_waits_out_a_rate_limit():
    answers = iter([httpx.Response(429), httpx.Response(429), httpx.Response(200, text=atom(GOOD))])
    f = finder(lambda r: next(answers), ["arxiv"])
    waits = []
    f._sleep = waits.append
    assert f.find(REF).state == "found"
    assert [w for w in waits if w] == [20, 40]


def test_listed_ids_are_fetched_together():
    calls = []

    def handler(r):
        calls.append(dict(r.url.params))
        return httpx.Response(200, text=atom(GOOD, OTHER))
    f = finder(handler, ["arxiv"])
    refs = [REF + " arXiv:2401.00001", "Cy Diaz. Something else entirely. arXiv:2401.00002, 2024."]
    f.prefetch(refs)
    assert [f.find(r).state for r in refs] == ["found", "found"]
    assert len(calls) == 1
