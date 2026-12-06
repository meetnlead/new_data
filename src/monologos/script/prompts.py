"""Prompt templates for the script writer and the memory summariser."""

from __future__ import annotations

from typing import Any

from ..context import Context
from .memory import Memory

# Backend-neutral non-verbal tags. Each TTS backend maps (or strips) them.
NONVERBAL_TAGS = ["[sighs]", "[laughs]", "[gasps]", "[breath]", "[clears throat]"]


def segment_schema(ctx: Context) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "beat": {"type": "string"},
            "paragraphs": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "emotion": {"type": "string", "enum": ctx.emotions},
                        "intensity": {"type": "number", "minimum": 0, "maximum": 1},
                    },
                    "required": ["text", "emotion", "intensity"],
                },
            },
        },
        "required": ["beat", "paragraphs"],
    }


SUMMARY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "new_facts": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "new_facts"],
}


def system_prompt(ctx: Context) -> str:
    c = ctx.character
    elements = "\n".join(f"- {e}" for e in ctx.narrative_elements) or "- (none given)"
    rules = "\n".join(f"- {r}" for r in ctx.rules)
    if ctx.nonverbal:
        nonverbal = (
            "You MAY place at most one non-verbal sound per paragraph, only from this list and only when it "
            f"truly fits: {', '.join(NONVERBAL_TAGS)}."
        )
    else:
        nonverbal = "Never write sound cues, brackets, asterisks or stage directions: only the spoken words."
    return f"""You are the writer of a long-running audio drama. You write an ENDLESS spoken monologue \
delivered by a single narrator. It will be read aloud by a speech synthesiser and mixed with ambient music, so \
everything you write must sound natural when spoken.

STORY BIBLE
Title: {ctx.title}
Topic: {ctx.topic}
Setting: {ctx.setting}
Tone: {ctx.tone or "(follow the topic and setting)"}
Narrative elements to weave in over time:
{elements}

NARRATOR
Name: {c.name}
Persona: {c.persona}
Speaking style: {c.speaking_style or "(natural)"}

WRITING RULES
- Write in {ctx.language_name}, first person, as {c.name} speaking. No headings, no lists, no markdown.
- {nonverbal}
- Paragraphs of 2 to 5 sentences. Prefer short and medium sentences; vary the rhythm; use ellipses for hesitation.
- Spell out numbers and avoid abbreviations or symbols that are hard to pronounce.
- The monologue never ends: never wrap up, never say goodbye, always leave a thread open.
- Stay consistent with established facts unless the drift instructions say the narrator's memory is failing.
- Do not repeat sentences or images already used; move the story forward a little in every segment.
- Tag every paragraph with the emotion that best describes HOW it is spoken, and an intensity from 0 to 1.
{rules}
Reply only with JSON matching the requested schema."""


def drift_instruction(drift: float) -> str:
    if drift < 0.2:
        return "The narrator is lucid and precise."
    if drift < 0.5:
        return ("The narrator's grip is loosening: occasional digressions, small contradictions, "
                "phrases that circle back to an obsession.")
    if drift < 0.8:
        return ("The narrator's memory is fraying: confuses names and dates, repeats obsessions, "
                "addresses someone who is not there, time slips between past and present.")
    return ("The narrator is close to dissolving: dreamlike associations, fragments, contradictions, "
            "yet every sentence stays grammatical and speakable.")


def segment_request(ctx: Context, memory: Memory, *, index: int, drift: float, focus: str,
                    avoid: str = "") -> str:
    n_par = max(2, round(ctx.segment_words / 85))
    parts = [f"Write segment {index} of the monologue: about {ctx.segment_words} words in {n_par} paragraphs."]
    parts.append(memory.to_prompt(drift))
    if focus:
        parts.append(f"In this segment, bring this narrative element into play (directly or obliquely): {focus}")
    parts.append(f"Coherence: {drift_instruction(drift)}")
    if avoid:
        parts.append(f"IMPORTANT: your previous attempt repeated earlier text. Avoid anything like: \"{avoid}\"")
    parts.append('In "beat", state in one short sentence what this segment adds to the story.')
    return "\n\n".join(parts)


def summary_request(ctx: Context, memory: Memory, old_paragraphs: list[str]) -> str:
    joined = "\n".join(old_paragraphs)
    return f"""You maintain the memory of an endless monologue by {ctx.character.name}.

Current summary of everything said so far:
{memory.summary or "(empty)"}

New passage to fold into the summary:
{joined}

Return JSON with:
- "summary": an updated summary of the whole story so far, at most 180 words, in {ctx.language_name}.
- "new_facts": short canonical facts introduced in the new passage (names, places, events, objects), at most 5."""
