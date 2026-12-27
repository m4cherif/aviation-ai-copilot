"""The example configuration stays complete, valid and free of secrets."""

from __future__ import annotations

from aviation_copilot.config import PROJECT_ROOT, Settings


def test_example_file_matches_the_settings() -> None:
    path = PROJECT_ROOT / ".env.example"
    lines = [line for line in path.read_text("utf-8").splitlines() if line and line[0] != "#"]
    values = dict(line.split("=", 1) for line in lines)
    assert {k.lower() for k in values} <= set(Settings.model_fields)
    assert not values["ANTHROPIC_API_KEY"]
    assert not values["OPENAI_API_KEY"]
    loaded = Settings(_env_file=path)
    assert loaded == Settings(_env_file=None)
