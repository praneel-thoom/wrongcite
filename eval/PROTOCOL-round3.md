# Third round: fewer false flags, written before any new paper was opened

**Why.** On a real run the app flagged 6 of 35 citations (17%) in arXiv 2610.38838, a real paper with no planted errors. The cited papers were matched correctly. The model scores loose but fair citations too low.

**Choosing.** New question wordings are compared on round two's papers, which are used up for testing. One wording and one threshold are frozen before the new papers are scored.

**New papers.** The first usable result (15 or more citations read) at position 80 of the October 2026 arXiv listings for cs.CL, cs.LG, cs.CV and q-fin (all finance), because the failure was on a finance paper.

**Sample.** Up to 25 real citations per paper, one per reference. 12 per paper with a source swapped in from another of the new papers. 12 per paper swapped within the same paper, reported without a pass mark.

**Pass mark.** At most 10% of real citations flagged, and at least 80% of swaps from other papers flagged. The old wording is scored on the same items. The new one ships only if it passes and flags fewer real citations than the old one.

**Known limit.** Only arXiv can be reached from the test machine, so journal papers found through Crossref or OpenAlex are not in this test.

## Widened before any new citation was scored

A critique of the project asked for a baseline, harder swaps and 30+ papers. This replaces the four-paper sample above. The four papers already downloaded are kept, and none of their citations had been scored.

**Papers.** 32: cs.CL, cs.LG, cs.CV, q-fin, cs.IR, cs.RO, cs.CR and cs.SE, the first usable October 2026 paper at listing positions 80, 110, 140 and 170. Four from each.

**Lookups.** 16 references per paper, chosen at random before looking anything up.

**Sample.** Per paper, from the references found: up to 10 real citations. The same citations are reused with wrong papers swapped in: up to 3 unrelated (from a paper in another category), up to 4 from the same paper's reference list and not cited in the same sentence, and up to 2 by the same first author.

**Compared on the same items.** The current app, the new wording if one is chosen, and embedding similarity (all-minilm; sentence against title plus abstract, sentence against title, and the higher of the two). Each method's threshold is set on round two's papers and frozen.

**Pass mark.** Real citations flagged: at most 10%. Unrelated swaps caught: at least 80%. Same-paper and same-author swaps are reported without a pass mark. The model earns its place only if it catches more hard swaps than embeddings do at a similar false flag rate.

## Notes added while collecting papers, before scoring

- One of the 32 papers (2610.13176) uses a reference style the app cut to one line per entry. I fixed the reader and read that paper again. The fix changed no other paper downloaded so far.
- A second embedding model, nomic-embed-text, was added so the baseline isn't only a very small one.
- Stray commas left by removed citation numbers are now cleaned out of the sentence before scoring.

## Frozen before scoring the new papers

- **New wording:** "Is the paper at least loosely related to what the sentence says around [CIT]? Citing a named method, dataset or tool, a survey, a textbook, an early paper or one example from another field all count as related. Answer No only if the paper is about a clearly different subject." Flag under **0.50**.
- **Current app:** flag under 0.265.
- **Embeddings:** nomic-embed-text, sentence against title plus abstract, flag under 0.629. all-minilm, same input, with its cutoff at 5 of 86 real flagged on round two.
- Because cutoffs drift, methods are also compared at the same false flag rate on the new papers, and by AUC.
- On round two's papers the new wording flagged 1 of 86 real citations and caught 46 of 48 unrelated swaps and 12 of 48 same-paper swaps. The current wording at the same false flag count catches 43 and 14. So the new wording is not better at telling papers apart in general. Its gain is on loose but fair citations, like the ones flagged on a real run.
