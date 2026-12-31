"""Asks a small local model whether a citation could point to this paper.

The answer is the probability the model gives to "Yes", read from its first
token, so the cutoff can be tuned. The wording below is the wording that was
tested. If it changes, the threshold in config.py has to be chosen again.
"""
from __future__ import annotations

import math

import httpx

from . import config

_SYSTEM = "You check whether a citation points to the right paper."
_QUESTION = (
    "Is the paper at least loosely related to what the sentence says around [CIT]? Citing a "
    "named method, dataset or tool, a survey, a textbook, an early paper or one example from "
    "another field all count as related. Answer No only if the paper is about a clearly "
    "different subject. Answer with one word, Yes or No."
)


class ModelDown(Exception):
    """The model server can't be used. The message is safe to show to a user."""


def prompt(sentence: str, before: str, title: str, abstract: str) -> str:
    return (
        f"A sentence cites a paper at [CIT].\nSentence before: {before}\n"
        f"Sentence: {sentence[:900]}\n\nCited paper title: {title}\n"
        f"Start of the paper: {abstract[:1100]}\n\n{_QUESTION}"
    )


class Judge:
    def __init__(self, client: httpx.Client | None = None):
        self.client = client or httpx.Client(
            base_url=config.OLLAMA_URL, timeout=300, trust_env=False
        )

    def fit(self, sentence: str, before: str, title: str, abstract: str) -> float:
        """How likely the citation fits, from 0 to 1."""
        options = {"temperature": 0, "seed": 1, "num_ctx": 4096, "num_predict": 1}
        if config.MODEL_THREADS:
            options["num_thread"] = config.MODEL_THREADS
        body = {
            "model": config.MODEL,
            "messages": [
                {"role": "system", "content": _SYSTEM},
                {"role": "user", "content": prompt(sentence, before, title, abstract)},
            ],
            "stream": False, "think": False, "keep_alive": "30m",
            "logprobs": True, "top_logprobs": 10, "options": options,
        }
        try:
            response = self.client.post("/api/chat", json=body)
        except httpx.HTTPError as e:
            raise ModelDown("The model server isn't responding.") from e
        if response.status_code == 404:
            raise ModelDown(f"The model {config.MODEL} isn't installed. Run: ollama pull {config.MODEL}")
        if response.status_code != 200:
            raise ModelDown(f"The model server returned an error ({response.status_code}).")
        first = (response.json().get("logprobs") or [{}])[0].get("top_logprobs") or []
        yes = no = 1e-9
        for token in first:
            word = token["token"].strip().lower()
            if word == "yes":
                yes += math.exp(token["logprob"])
            elif word == "no":
                no += math.exp(token["logprob"])
        if yes + no < 0.01:
            raise ModelDown("The model gave an unusable answer.")
        return yes / (yes + no)
