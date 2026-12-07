"""Bounded memory so the monologue can run forever without overflowing the LLM context.

- `recent`: the last paragraphs, verbatim (continuity of voice and rhythm).
- `summary`: rolling summary of everything older, rewritten by the LLM.
- `canon`: short facts established so far (names, places, events).
- `beats`: one line per segment of what it added, to avoid retreading the same ground.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class Memory:
    summary: str = ""
    canon: list[str] = field(default_factory=list)
    recent: list[str] = field(default_factory=list)
    beats: list[str] = field(default_factory=list)
    words_total: int = 0
    window: int = 10  # paragraphs kept verbatim
    max_canon: int = 40
    max_beats: int = 12

    def add(self, paragraphs: list[str], beat: str) -> None:
        self.recent.extend(paragraphs)
        self.words_total += sum(len(p.split()) for p in paragraphs)
        if beat:
            self.beats.append(beat)
            self.beats = self.beats[-self.max_beats :]

    def overflow(self) -> list[str]:
        """Paragraphs that no longer fit in the window and must be folded into the summary."""
        extra = len(self.recent) - self.window
        return self.recent[:extra] if extra > 0 else []

    def fold(self, summary: str, new_facts: list[str], folded: int) -> None:
        self.summary = summary.strip()
        for fact in new_facts:
            fact = fact.strip()
            if fact and fact not in self.canon:
                self.canon.append(fact)
        self.canon = self.canon[-self.max_canon :]
        self.recent = self.recent[folded:]

    shown: int = 4  # paragraphs shown verbatim to the writer; more makes small models copy phrases

    def visible_recent(self, drift: float) -> list[str]:
        # The more the narrator drifts, the less of the recent past it "sees".
        keep = max(2, round(min(self.window, self.shown) * (1.0 - 0.5 * drift)))
        return self.recent[-keep:]

    def to_prompt(self, drift: float) -> str:
        parts = []
        if self.summary:
            parts.append(f"STORY SO FAR (summary):\n{self.summary}")
        if self.canon:
            # With drift the narrator may misremember canon, but the writer still sees it.
            parts.append("ESTABLISHED FACTS:\n" + "\n".join(f"- {c}" for c in self.canon))
        if self.beats:
            parts.append("RECENT BEATS (do not repeat them, build on them):\n" + "\n".join(f"- {b}" for b in self.beats))
        recent = self.visible_recent(drift)
        if recent:
            parts.append("LAST WORDS SPOKEN (continue seamlessly from here):\n" + "\n\n".join(recent))
        else:
            parts.append("This is the very beginning of the monologue: open in the middle of a thought, no greeting.")
        return "\n\n".join(parts)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Memory":
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)
