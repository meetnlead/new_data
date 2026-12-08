"""The story context: what the user writes in a YAML file."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, field_validator

DEFAULT_EMOTIONS = [
    "neutral",
    "calm",
    "wistful",
    "melancholy",
    "tender",
    "hopeful",
    "joy",
    "excitement",
    "awe",
    "confusion",
    "anxiety",
    "fear",
    "dread",
    "sadness",
    "grief",
    "bitterness",
    "contained anger",
    "anger",
    "whisper",
]

LANGUAGE_NAMES = {"en": "English", "es": "Spanish", "pt": "Portuguese", "fr": "French", "de": "German", "it": "Italian"}


class Character(BaseModel):
    name: str
    persona: str = Field(description="Who the narrator is: background, obsessions, wounds, secrets.")
    speaking_style: str = ""
    # Voice id understood by the TTS backend (Bark preset, Orpheus voice, Kokoro voice...).
    voice: str = "v2/en_speaker_6"
    # Optional reference recording for cloning backends (Chatterbox). Relative to the YAML file.
    voice_ref: str | None = None


class Drift(BaseModel):
    """Controlled loss of coherence, used as a narrative device.

    0.0 = lucid and consistent; 1.0 = dissolving, dreamlike, contradictory.
    The value moves linearly from `start` to `end` over `over_minutes` of audio.
    """

    start: float = Field(0.0, ge=0.0, le=1.0)
    end: float = Field(0.0, ge=0.0, le=1.0)
    over_minutes: float | None = Field(None, gt=0)
    # Optional story-specific wording for the four drift levels (<0.2, <0.5, <0.8, >=0.8).
    instructions: list[str] = Field(default_factory=list, max_length=4)


class Pauses(BaseModel):
    sentence_ms: int = 350
    paragraph_ms: int = 1200
    segment_ms: int = 2500


class LLMSettings(BaseModel):
    provider: str = "ollama"  # ollama | openai_compat | fake
    model: str = "qwen2.5:7b-instruct"
    base_url: str = "http://localhost:11434"
    api_key_env: str | None = None  # name of the env var holding the key (openai_compat)
    temperature: float = 0.8
    num_ctx: int = 8192
    timeout_s: float = 600.0


class TTSSettings(BaseModel):
    backend: str = "bark"  # bark | chatterbox | orpheus | kokoro | dummy
    options: dict[str, Any] = Field(default_factory=dict)


class AudioSettings(BaseModel):
    sample_rate: int = 48000
    bit_depth: int = 24
    target_lufs: float = -19.0  # a stem with headroom for mixing in the DAW
    peak_dbfs: float = -1.0


class AudioPlan(BaseModel):
    """One finished audio of the episode: a self-contained arc inside the larger story."""

    title: str
    premise: str = Field(description="What happens in this audio: the operation, the complication, the thread.")
    elements: list[str] = Field(default_factory=list, description="Concrete details to bring in, in order.")
    ending: str = Field("", description="How this audio closes: the resolution and the final image.")


class Act(BaseModel):
    title: str
    mission_time: str = ""
    summary: str = ""
    audios: list[AudioPlan] = Field(default_factory=list)


class Episode(BaseModel):
    """Structure for long episodes: acts made of audios, each audio with its own arc.

    Every audio lasts `audio_minutes` and is written in segments; the segments of one audio walk
    through `arc` in order (frame first, ending last), and each segment leans on one `registers`
    entry in rotation, so the monologue alternates between operations, feelings, faults, etc.
    """

    premise: str = ""
    audio_minutes: float = Field(30, gt=0)
    arc: list[str] = Field(default_factory=lambda: [
        "frame: drop the listener into the middle of the moment; where and when we are",
        "context: the task at hand and what is at stake",
        "development: the operation unfolds; a detail catches the narrator's attention",
        "complication: something goes wrong or does not add up",
        "climax: the narrator faces it",
        "resolution: what was done about it, and what it cost",
        "ending: a closing image that resolves this audio and leaves one thread open",
    ])
    registers: list[str] = Field(default_factory=list)
    acts: list[Act] = Field(default_factory=list)
    # Sound-design cues for the DAW: cue name -> keywords. Paragraphs that mention a keyword are
    # listed in cues.csv with their time inside each take (e.g. where to place a designed sound).
    cues: dict[str, list[str]] = Field(default_factory=dict)

    def audios(self) -> list[tuple[int, Act, AudioPlan]]:
        """(act number, act, audio) for every audio, in order."""
        return [(n, act, audio) for n, act in enumerate(self.acts, 1) for audio in act.audios]


class Context(BaseModel):
    title: str
    topic: str
    setting: str
    narrative_elements: list[str] = Field(default_factory=list)
    character: Character
    tone: str = ""
    rules: list[str] = Field(default_factory=list)
    language: str = "en"

    segment_words: int = Field(350, ge=60, le=2000)
    total_minutes: float | None = Field(60, gt=0)  # None = endless
    words_per_minute: float = Field(140, gt=0)

    drift: Drift = Field(default_factory=Drift)
    pauses: Pauses = Field(default_factory=Pauses)
    nonverbal: bool = False
    emotions: list[str] = Field(default_factory=lambda: list(DEFAULT_EMOTIONS))
    episode: Episode | None = None
    # Extra voices for multi-speaker sessions: speaker name -> TTS voice (preset or reference file).
    voices: dict[str, str] = Field(default_factory=dict)

    llm: LLMSettings = Field(default_factory=LLMSettings)
    tts: TTSSettings = Field(default_factory=TTSSettings)
    audio: AudioSettings = Field(default_factory=AudioSettings)
    seed: int = 1234

    # Directory of the YAML file, used to resolve relative paths. Not part of the YAML.
    base_dir: Path = Field(default_factory=Path.cwd, exclude=True)

    @field_validator("emotions")
    @classmethod
    def _emotions_not_empty(cls, v: list[str]) -> list[str]:
        v = [e.strip() for e in v if e.strip()]
        if not v:
            raise ValueError("emotions must not be empty")
        if "neutral" not in v:
            v.insert(0, "neutral")
        return v

    @property
    def language_name(self) -> str:
        return LANGUAGE_NAMES.get(self.language, self.language)

    @property
    def slug(self) -> str:
        return slugify(self.title)

    @property
    def segments_per_audio(self) -> int:
        minutes = self.episode.audio_minutes if self.episode else 30
        return max(1, round(minutes * self.words_per_minute / self.segment_words))

    @property
    def planned_minutes(self) -> float | None:
        """Length of the episode plan, if there is one with audios."""
        if not self.episode or not self.episode.audios():
            return None
        return len(self.episode.audios()) * self.segments_per_audio * self.segment_words / self.words_per_minute

    def drift_at(self, minute: float) -> float:
        d = self.drift
        span = d.over_minutes or self.total_minutes or self.planned_minutes or 120.0
        t = min(1.0, max(0.0, minute / span))
        return round(d.start + (d.end - d.start) * t, 3)

    def resolve(self, path: str | None) -> Path | None:
        if not path:
            return None
        p = Path(path)
        return p if p.is_absolute() else (self.base_dir / p)


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text or "monologue"


def load_context(path: str | Path) -> Context:
    path = Path(path)
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    ctx = Context.model_validate(data)
    ctx.base_dir = path.resolve().parent
    return ctx
