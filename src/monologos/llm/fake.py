"""Deterministic offline LLM for tests and dry runs (no model, no network)."""

from __future__ import annotations

import json
from typing import Any

_SUBJECTS = ["The lamp", "The sea", "My father", "The letter", "The ship", "The wind", "The stairs", "The fog"]
_VERBS = ["remembers", "hides", "calls", "forgets", "carries", "waits for", "breaks", "answers"]
_OBJECTS = ["the old names", "a light at dawn", "the salt in my hands", "every unsent word",
            "the hour before the storm", "a door that was never there", "the counting of waves", "my voice"]


class FakeLLM:
    def __init__(self) -> None:
        self.calls = 0
        self.requests: list[list[dict[str, str]]] = []

    def _sentence(self, n: int) -> str:
        s = _SUBJECTS[n % len(_SUBJECTS)]
        v = _VERBS[(n // len(_SUBJECTS)) % len(_VERBS)]
        o = _OBJECTS[(n * 7 + n // 3) % len(_OBJECTS)]
        return f"{s} {v} {o}, number {n}."

    def chat(self, messages: list[dict[str, str]], *, schema: dict[str, Any] | None = None,
             temperature: float | None = None) -> str:
        self.calls += 1
        self.requests.append(messages)
        props = (schema or {}).get("properties", {})
        if "beats" in props:
            n = props["beats"].get("minItems", 3)
            return json.dumps({"beats": [f"Beat {k + 1} of call {self.calls}: event number {k + 1}." for k in range(n)]})
        if "summary" in props:
            return json.dumps({"summary": f"Summary #{self.calls}: the keeper keeps talking.",
                               "new_facts": [f"fact {self.calls}"]})
        emotions = props.get("paragraphs", {}).get("items", {}).get("properties", {}) \
            .get("emotion", {}).get("enum", ["neutral"])
        paragraphs = []
        base = self.calls * 100
        for i in range(4):
            sentences = " ".join(self._sentence(base + i * 10 + k) for k in range(5))
            paragraphs.append({"text": sentences, "emotion": emotions[(self.calls + i) % len(emotions)],
                               "intensity": round(0.3 + 0.15 * i, 2)})
        return json.dumps({"beat": f"beat {self.calls}", "paragraphs": paragraphs})
