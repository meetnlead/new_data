from pathlib import Path

import pytest

from monologos.context import Context, load_context

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "lighthouse.yaml"


@pytest.fixture
def ctx() -> Context:
    c = load_context(EXAMPLE)
    c.llm.provider = "fake"
    c.tts.backend = "dummy"
    c.tts.options = {}
    c.total_minutes = 6
    c.audio.sample_rate = 24000  # keep tests fast
    return c
