"""Prompt templates for the script writer and the memory summariser."""

from __future__ import annotations

from typing import Any

from dataclasses import dataclass

from ..context import Act, AudioPlan, Context
from .memory import Memory


@dataclass
class PlanPosition:
    act_no: int
    act: Act
    audio_no: int
    total_audios: int
    audio: AudioPlan
    previous: AudioPlan | None
    segment_no: int  # 1-based, inside the audio
    segments: int
    stage: str
    register: str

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
    if ctx.episode and ctx.episode.audios():
        ending_rule = (
            "- The episode is made of audios that are published one by one. Each audio is a complete story arc "
            "(frame, context, development, complication, resolution, ending) but it starts in the middle of the "
            "flow, without greetings or introductions. Only the last segment of an audio closes it, with a "
            "resonant final image; never say goodbye for good, the next audio continues the journey.")
        acts = "\n".join(f"- Act {n}: {a.title}" + (f" ({a.mission_time})" if a.mission_time else "") +
                          (f". {a.summary}" if a.summary else "") for n, a in enumerate(ctx.episode.acts, 1))
        episode = f"""
EPISODE
Premise: {ctx.episode.premise or "(follow the topic)"}
Acts:
{acts}
"""
    else:
        ending_rule = "- The monologue never ends: never wrap up, never say goodbye, always leave a thread open."
        episode = ""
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
{episode}
NARRATOR
Name: {c.name}
Persona: {c.persona}
Speaking style: {c.speaking_style or "(natural)"}

WRITING RULES
- Write in {ctx.language_name}, first person, as {c.name} speaking. No headings, no lists, no markdown.
- {nonverbal}
- Paragraphs of 2 to 5 sentences. Prefer short and medium sentences; vary the rhythm; use ellipses for hesitation.
- Spell out numbers and avoid abbreviations or symbols that are hard to pronounce.
{ending_rule}
- Stay consistent with established facts unless the drift instructions say the narrator's memory is failing.
- Do not repeat sentences or images already used; move the story forward a little in every segment.
- Tag every paragraph with the emotion that best describes HOW it is spoken, and an intensity from 0 to 1.
{rules}
Reply only with JSON matching the requested schema."""


def drift_instruction(drift: float, custom: list[str] | None = None) -> str:
    if custom:
        level = 0 if drift < 0.2 else 1 if drift < 0.5 else 2 if drift < 0.8 else 3
        return custom[min(level, len(custom) - 1)]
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


def plan_brief(ctx: Context, pos: "PlanPosition") -> str:
    """What the writer must know about where this segment sits in the episode plan."""
    lines = [f"EPISODE PLAN: act {pos.act_no} \"{pos.act.title}\"" +
             (f" ({pos.act.mission_time})" if pos.act.mission_time else "") +
             f", audio {pos.audio_no} of {pos.total_audios}: \"{pos.audio.title}\"."]
    lines.append(f"This audio: {pos.audio.premise}")
    if pos.audio.ending:
        lines.append(f"How this audio ends: {pos.audio.ending}")
    lines.append(f"This is segment {pos.segment_no} of {pos.segments} of this audio. Stage of the arc: {pos.stage}.")
    if pos.segment_no == 1:
        lines.append("It is the first segment of a new audio: open in the middle of the moment, with a concrete "
                     "detail that tells where and when we are. No greeting, no recap of the previous audio.")
        if pos.previous:
            lines.append(f"The previous audio was \"{pos.previous.title}\" and ended like this: {pos.previous.ending}")
    elif pos.segment_no == pos.segments and pos.audio_no == pos.total_audios:
        lines.append("It is the LAST segment of the WHOLE EPISODE: land the planned ending of the story with a "
                     "final image. This time the journey really ends.")
    elif pos.segment_no == pos.segments:
        lines.append("It is the LAST segment of this audio: bring its arc to the planned ending and finish on a "
                     "resonant image. Do not start new threads beyond the one that stays open.")
    else:
        lines.append("Do not reach the ending of this audio yet.")
    if pos.register:
        lines.append(f"Dominant register of this segment: {pos.register}")
    return "\n".join(lines)


def segment_request(ctx: Context, memory: Memory, *, index: int, drift: float, focus: str,
                    avoid: str = "", plan: "PlanPosition | None" = None) -> str:
    n_par = max(2, round(ctx.segment_words / 85))
    parts = [f"Write segment {index} of the monologue: about {ctx.segment_words} words in {n_par} paragraphs."]
    parts.append(memory.to_prompt(drift))
    if plan:
        parts.append(plan_brief(ctx, plan))
    if focus:
        parts.append(f"In this segment, bring this narrative element into play (directly or obliquely): {focus}")
    parts.append(f"Coherence: {drift_instruction(drift, ctx.drift.instructions)}")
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
