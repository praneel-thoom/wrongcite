# End to end test on real PDFs, written before running it

**Question.** Starting from a computer science PDF, can the tool read the citations, find the cited papers and flag wrong sources without flagging good ones?

**Papers (October 2026, arXiv, picked from title listings before reading them):** 2610.39413 (language), 2610.23795 (vision), 2610.01028 and 2610.01435 (machine learning).

**Sample.** Up to 10 citations per paper, chosen at random from those whose cited paper was found, plus 5 per paper with a different cited paper swapped in. The judge, threshold and two-search setup are the ones frozen in the first test: Qwen3.5 4B, 0.421.

**Pass mark**
1. Cited papers found and opened: at least 70% of references.
2. Right paper: at least 95% of downloads match the reference.
3. False flags: at most 10% of real citations. I check each flag by hand against the cited paper. A flag on a citation that truly isn't covered is not a false flag.
4. Swapped papers flagged: at least 80%.

**Known limit.** Only arXiv can be reached from the test machine, so papers published only elsewhere count as not found.

## Second round, written after round one failed and before the new papers were opened

Round one flagged 12 of 40 real citations. Many computer science citations name a tool, model or dataset ("we use XGBoost [1]") rather than state a finding, so asking "do passages support this?" is the wrong question.

**New question to the model:** could an author reasonably cite this paper here? It sees the sentence, the cited paper's title and its abstract. No passage search. Flag when the "Yes" probability is under 0.265. That threshold and wording were chosen on the round one papers (2 of 40 real flagged, 14 of 20 swapped flagged), so that result does not count.

**New papers:** four that were not used before, the first usable result at position 40 in the October 2026 arXiv listings for cs.CL, cs.CV, cs.LG and cs.IR.

**Sample:** up to 25 real citations per paper. Two kinds of wrong source: 12 per paper swapped with another reference from the same paper (hard, often the same topic), and 12 per paper swapped with a reference from one of the other papers (easier, closer to a made-up or mixed-up reference).

**Pass mark:** at most 10% of real citations flagged, at least 80% of swaps from other papers flagged. Same-paper swaps are reported without a pass mark.
