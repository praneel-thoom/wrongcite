import pytest
from conftest import make_pdf

from wrongcite import pdf


@pytest.mark.parametrize("reference, title, author", [
    ("M. Arjovsky, L. Bottou, and D. Lopez-Paz. Invariant risk minimization. arXiv preprint, 2019.",
     "Invariant risk minimization", "Arjovsky"),
    ("Zongwan Cao and Lucy Wang. 2026. Clarify or answer: Learning to ask. In Proceedings of X.",
     "Clarify or answer: Learning to ask", "Cao"),
    ('S. Li, F. Xue, and R. Hong, "Multimodal graph embedding," IEEE Trans., vol. 36, no. 2, 2024.',
     "Multimodal graph embedding", "Li"),
    ("Zelin Gao et al. Advancing open-source world models. arXiv preprint arXiv:2601.20540, 2026.",
     "Advancing open-source world models", "Gao"),
    ("Ann Smith and Bo Li. A very good paper. In Proc. X, 2024.", "A very good paper", "Smith"),
    ("Jacob Cohen. 1988. Statistical Power Analysis. Erlbaum.", "Statistical Power Analysis", "Cohen"),
])
def test_title_and_author(reference, title, author):
    assert pdf.title_of(reference) == title
    assert pdf.first_author(reference) == author


def refs(found):
    return {c.ref: c.sentence for c in found}


def test_numeric_ranges_and_lists():
    references = {str(n): "x" for n in range(1, 9)}
    found = refs(pdf._numeric_citations(["Many people did this [1, 3-5] and also that [8]."], references))
    assert set(found) == {"1", "3", "4", "5", "8"}
    assert found["8"] == "Many people did this and also that [CIT]."


def test_huge_range_is_ignored():
    assert not list(pdf._numeric_citations(["Values in [1-99999999] are fine."], {"1": "x"}))


def test_author_year():
    references = {"0": "Ann Müller and Bo Li. 2024. One thing. X.", "1": "Cy Diaz. Two things. Y, 2023."}
    found = refs(pdf._author_year_citations(
        ["Muller and Li (2024) did it, and so did others (Diaz, 2023)."], references))
    assert set(found) == {"0", "1"}
    assert "Diaz" not in found["1"] and "[CIT]" in found["1"]


def test_reads_a_whole_pdf(tmp_path, pdf):
    from wrongcite.pdf import read_paper
    path = tmp_path / "a.pdf"
    path.write_bytes(pdf)
    paper = read_paper(path)
    assert paper.style == "numeric"
    assert [c.ref for c in paper.citations] == list("1234567")


def test_clear_errors(tmp_path):
    path = tmp_path / "a.pdf"
    path.write_bytes(b"%PDF-1.4 nonsense")
    with pytest.raises(pdf.UnreadablePaper):
        pdf.read_paper(path)
    path.write_bytes(make_pdf(["No citations here at all."], []).replace(b"References", b"Referencez"))
    with pytest.raises(pdf.UnreadablePaper):
        pdf.read_paper(path)


def test_intervals_are_not_citations():
    found = pdf._numeric_citations(["The score is scaled to the range [0, 1] for all of them."], {"1": "x"})
    assert not list(found)


def test_no_stray_commas_are_left():
    references = {str(n): "x" for n in range(1, 4)}
    found = refs(pdf._numeric_citations(["This has been studied before [1], [2], [3] in depth."], references))
    assert found["1"] == "This has been studied before [CIT], in depth."
    assert found["3"].count(",") <= 1


def test_references_without_indents(tmp_path):
    # AAAI style: continuation lines start at the same edge as new entries.
    body = [f"We follow the earlier work on topic {n} here (Author{w}, 2024)." for n, w in enumerate("abcdefg")]
    references = [line for w in "abcdefg" for line in (
        f"Author{w}, B.; and Other, C. 2024. A long title that is bro-",
        f"ken over lines about topic{w}. In Proceedings of Something.")]
    path = tmp_path / "a.pdf"
    path.write_bytes(make_pdf(body, references))
    paper = pdf.read_paper(path)
    assert len(paper.references) == 7
    assert pdf.title_of(paper.references["0"]) == "A long title that is broken over lines about topica"
