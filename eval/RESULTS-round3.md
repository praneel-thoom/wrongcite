# Round three: fewer false flags, 31 new papers and an embedding baseline

**Verdict: ship the new wording.** It flagged 6 of 245 real citations, down from 13, and it passed both marks set beforehand. The rules are in [PROTOCOL-round3.md](PROTOCOL-round3.md).

## Results at the cutoffs fixed before the test

| | New wording | Old wording | nomic-embed-text | all-minilm | Pass mark |
|-|-|-|-|-|-|
| Real citations flagged | **6 of 245 (2%)** | 13 (5%) | 13 (5%) | 13 (5%) | 10% or less |
| Unrelated papers caught | **83 of 89 (93%)** | 85 (96%) | 58 (65%) | 63 (71%) | 80% or more |
| Same-author papers caught | 39 of 60 (65%) | 51 (85%) | 33 (55%) | 24 (40%) | none |
| Same-paper swaps caught | 49 of 115 (43%) | 63 (55%) | 38 (33%) | 27 (23%) | none |

95% ranges for the new wording: 1 to 5%, 86 to 97%, 52 to 76% and 34 to 52%. They treat citations as independent, so they are somewhat too narrow, because citations from one paper resemble each other.

## Results at the same false flag rate (6 of 245)

| | New wording | Old wording | nomic-embed-text | all-minilm |
|-|-|-|-|-|
| Unrelated papers caught | 83 of 89 | 83 | 43 | 45 |
| Same-author papers caught | 42 of 60 | 40 | 23 | 13 |
| Same-paper swaps caught | 54 of 115 | 51 | 25 | 14 |

## What this shows

- **The model earns its place.** At the same false flag rate it catches about twice as many wrong papers as the better embedding model, in every group.
- **The new wording is a trade, not a free win.** At the same false flag rate the two wordings are about equal. The new one stops flagging 7 real citations and adds no new false flags, but at its cutoff it also misses more hard swaps.
- **Why ship it:** a real paper has far more good citations than bad ones, so false flags cost more. It also fixes loose but fair citations, which is where the old wording failed on a real run (6 of 35 flagged).
- **No real errors were found.** I checked the 6 flags by hand against the sentence and the cited paper's title. Five are good citations. One is a reading error: the interval "[0, 1]" was taken as citation 1. It counts as a false flag here and has since been fixed.

## Limits

- Only arXiv could be reached, and it had 274 of the 512 references looked up (54%). Accuracy on papers found through Crossref or OpenAlex is not measured.
- Swapped citations are artificial.
- "Same author" means the same first author name, so some may be a different person with that name.
- A swapped-in paper can sometimes be a fair citation by chance, mostly in the same-paper group. That makes the catch rates slightly too low.
- 32 papers were collected. One had no reference with an abstract on arXiv, so 31 were scored.
