# wrongcite

Finds citations in a paper that may point to the wrong source. Upload one PDF, and it lists the citations worth a second look. It runs on a small local model, with no paid API and no GPU needed.

It answers one question per citation: **is this paper at least loosely related to what the sentence says?** It does not check numbers, quotes or whether a claim is overstated.

## How it works

1. **Read** the PDF: the reference list and every sentence that cites something.
2. **Find** each cited paper's title and abstract in arXiv, then Crossref, then OpenAlex.
3. **Judge** each citation with Qwen3.5 4B, using the sentence, the title and the abstract. The result is a probability, and low ones are flagged.
4. **Report** what to look at, what wasn't found and what couldn't be checked.

The run is a LangGraph graph with one task per reference and one per citation. Finished tasks are saved to SQLite as they complete, so a run that is killed picks up where it stopped. A test kills the process with SIGKILL and confirms no finished citation is judged twice.

## How well it works

Tested on 509 citations from 31 papers that were not used for tuning, across eight arXiv categories:

| | This app | Embedding similarity |
|-|-|-|
| Real citations wrongly flagged | 6 of 245 (2%) | 6 of 245 (2%) |
| Unrelated paper swapped in, caught | 83 of 89 (93%) | 43 of 89 (48%) |
| Paper by the same first author swapped in, caught | 39 of 60 (65%) | 23 of 60 (38%) |
| Another reference from the same paper swapped in, caught | 49 of 115 (43%) | 25 of 115 (22%) |

The embedding column is nomic-embed-text, with its cutoff moved so both flag the same number of real citations. The wrong citations were made on purpose by swapping papers. All six flagged real citations were good ones when checked by hand, so the test found no real mistakes in published papers. Details are in [eval/RESULTS-round3.md](eval/RESULTS-round3.md), and `python eval/score.py` recomputes the table.

All test references were found on arXiv. Accuracy on papers found through Crossref or OpenAlex has not been measured.

## Run it

You need Python 3.11 or newer and [Ollama](https://ollama.com).

```bash
ollama pull qwen3.5:4b
pip install -e .
wrongcite serve              # then open http://127.0.0.1:8000
wrongcite check paper.pdf    # or use the command line
```

## Settings

Set these as environment variables.

| Variable | Default | What it does |
|-|-|-|
| `WRONGCITE_MAX_CITATIONS` | 40 | Citations checked per paper |
| `WRONGCITE_MAX_PAGES` | 60 | Page limit |
| `WRONGCITE_MAX_MB` | 15 | Upload size limit |
| `WRONGCITE_MAX_QUEUE` | 5 | Papers that can be waiting or running |
| `WRONGCITE_MAX_PER_VISITOR` | no limit | Papers one visitor can check in 24 hours |
| `WRONGCITE_MAX_PER_DAY` | no limit | Papers the whole site accepts in 24 hours |
| `WRONGCITE_KEEP_HOURS` | 24 | How long results are kept |
| `WRONGCITE_SOURCES` | `arxiv,crossref,openalex` | Where to look for papers |
| `WRONGCITE_CONTACT_EMAIL` | none | Gives you Crossref's faster queue |
| `WRONGCITE_OPENALEX_KEY` | none | Raises OpenAlex's daily limit |
| `WRONGCITE_OLLAMA_URL` | `http://127.0.0.1:11434` | Model server |

`src/wrongcite/config.py` has the rest. If you change the model or its wording, the threshold has to be chosen again.

## Put it online

`deploy_modal.py` hosts it on [Modal](https://modal.com). The site runs on a small CPU container, and a T4 GPU starts only for the model checks. Both shut down when nobody is using them.

```bash
pip install modal
modal setup
modal deploy deploy_modal.py
```

Before sharing the link, set a monthly budget and a spend limit on Modal's [usage page](https://modal.com/settings/usage). The site accepts 5 papers a day from each visitor and 30 in total, which you can change in `deploy_modal.py`.

The site works on the container's own disk and copies its data to a Modal Volume every few seconds. If the container is lost, a check continues from the last copy. PDFs are deleted once checked, and results after about a day. Visitor addresses are stored only as salted hashes, to count uploads.

## Known limits

- Papers need a "References" or "Bibliography" heading. Scanned PDFs and superscript citation numbers aren't supported.
- "Paper not found" does not mean a reference is made up. Books and websites are often missing from these databases.
- arXiv limits how fast it can be asked, so a long reference list takes a few minutes, and longer if arXiv says to slow down.
- A wrong paper on the right topic is often missed. More than half of same-paper swaps got through.
- There is no sign-in. A public site relies on the daily limits below.

## Tests

```bash
pip install -e ".[dev]"
pytest
```

## Credit

The evaluation approach was informed by [RefVerifier](https://arxiv.org/abs/2609.07652) (Mocan, Angermeir and Kreitz, 2026). No code from it is used.
