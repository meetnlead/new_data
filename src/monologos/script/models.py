"""Script data: what the LLM writes and the renderer voices."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field


class Paragraph(BaseModel):
    text: str
    emotion: str = "neutral"
    intensity: float = Field(0.5, ge=0.0, le=1.0)

    @property
    def words(self) -> int:
        return len(self.text.split())


class Segment(BaseModel):
    index: int  # 1-based
    beat: str = ""  # what this segment advances in the story (written by the LLM)
    focus: str = ""  # narrative element emphasised in this segment
    drift: float = 0.0
    # Position in the episode plan (0 when the context has no plan).
    act: int = 0
    audio: int = 0
    stage: str = ""
    # Short-chronicle sessions: spoken mission time and a working title (empty for long episodes).
    met: str = ""
    title: str = ""
    # Short clips: who speaks (a key of the context's `voices`, empty = the narrator) and TTS overrides
    # for this clip only (e.g. {"text_temp": 0.85}). Both are part of the render fingerprint.
    speaker: str = ""
    tts: dict[str, float] = Field(default_factory=dict)
    paragraphs: list[Paragraph]

    @property
    def words(self) -> int:
        return sum(p.words for p in self.paragraphs)


def read_script(path: Path) -> list[Segment]:
    if not path.exists():
        return []
    segments: list[Segment] = []
    with path.open("r", encoding="utf-8") as fh:
        for line_no, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                segments.append(Segment.model_validate_json(line))
            except ValueError as exc:  # keep going: a hand-edited line may be broken
                raise ValueError(f"{path}:{line_no}: invalid segment: {exc}") from exc
    return segments


def append_segment(path: Path, segment: Segment) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(segment.model_dump_json() + "\n")


def write_markdown(path: Path, title: str, segments: list[Segment]) -> None:
    """Human-readable view of the script (the .jsonl file stays the source of truth)."""
    lines = [f"# {title}", ""]
    previous_audio = 0
    for seg in segments:
        if seg.audio and seg.audio != previous_audio:
            lines += [f"# Audio {seg.audio:02d} (act {seg.act})", ""]
            previous_audio = seg.audio
        lines.append(f"## Segment {seg.index:04d}  (drift {seg.drift:.2f})" + (f"  · {seg.stage}" if seg.stage else ""))
        if seg.beat:
            lines.append(f"*Beat:* {seg.beat}")
        lines.append("")
        for p in seg.paragraphs:
            lines.append(f"**[{p.emotion} {p.intensity:.1f}]** {p.text}")
            lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def dump_json(path: Path, data: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
