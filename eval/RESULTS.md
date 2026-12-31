# Whole path on real computer science PDFs: results

**Verdict: build it, with a different question to the model.** The original question failed on real PDFs. A simpler one passed on four new papers.

## Round one: "do passages in the cited paper support this sentence?"

| Pass mark | Limit | Result |
|-|-|-|
| Cited papers found and opened | 70% or more | 100 of 130 (77%), pass |
| Real citations wrongly flagged | 10% or less | **12 of 40 (30%), fail** |
| Swapped papers flagged | 80% or more | **12 of 20 (60%), fail** |

The 12 flagged citations all looked like reasonable citations to me. Many name a tool, model or dataset ("we use XGBoost [1]"), so there is no finding for a passage to support. I judged these from the flagged sentence, the cited paper's title and the model's quote, with text searches in five of the cited papers. I did not read each paper in full.

No download was matched to a paper with a different title. One reference was rejected because the paper's arXiv title differs from the one in the reference list.

## Round two: "could an author reasonably cite this paper here?"

The model sees the sentence, the cited paper's title and its abstract. The wording and the threshold were set on round one's papers, then frozen and tested on four new ones.

| Pass mark | Limit | Result | 95% range |
|-|-|-|-|
| Real citations flagged | 10% or less | **6 of 86 (7%), pass** | 3 to 14% |
| Source swapped in from an unrelated paper's references | 80% or more | **46 of 48 (96%), pass** | 86 to 99% |
| Source swapped with another reference in the same paper | no mark | 23 of 48 (48%) | 34 to 62% |
| Median time per citation, 4 CPU cores | no mark | 5.8 s | |

Four of the 6 flagged real citations came from one paper. One of them may be a true mismatch: a sentence about removing noise between data types cites a paper on position encoding for long text. It is still counted as a false flag.

## What this means

- **Good at:** a source from the wrong topic, such as a mixed-up or carelessly generated reference.
- **Weak at:** a wrong paper from the right topic. It catches about half.
- **Flags are prompts to look, not verdicts.** A paper with 40 good citations would get about 3 false flags. If wrong sources are rare, most flags will be false.
- **Finding papers is the bigger gap.** In round two, only 100 of 157 references (64%) were found. Only arXiv was reachable here. A live site could also use Crossref, OpenAlex and Semantic Scholar.
- **"Not found" does not mean "made up".** Until those other sources are added, the tool cannot tell the two apart.

## Limits

- Swapped sources are artificial. No real-life wrong citations were available to test on.
- Eight papers, all from October 2026 on arXiv.
- One reference style (quoted titles) was not handled at first. I fixed the reader after opening the new papers. The model's question and threshold did not change.
- In round two the abstract came from arXiv's listing. In round one it came from the first page of the PDF.
