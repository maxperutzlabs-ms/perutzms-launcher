"""Unit tests for the definition files that the documentation shows as examples."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from perutzms_launcher.definitions import Level, load_definition_file, parse_definition_file
from perutzms_launcher.merge import merge_definitions

REPOSITORY = Path(__file__).resolve().parents[2]
DEFAULT_CONFIGURATION = REPOSITORY / "tests" / "data" / "default_configuration.toml"


def find_examples(page_name: str) -> list[str]:
    page = (REPOSITORY / "docs" / page_name).read_text(encoding="utf-8")
    examples = re.findall(r"^ *```toml\n(.*?)^ *```$", page, flags=re.DOTALL | re.MULTILINE)
    assert len(examples) == page.count("```toml") > 0
    return examples


class TestExamples:
    @pytest.mark.parametrize("page_name", ["add-tools.md", "configuration.md"])
    def test_every_example_can_be_used(self, page_name: str) -> None:
        default = load_definition_file(DEFAULT_CONFIGURATION, Level.DEFAULT)
        for number, example in enumerate(find_examples(page_name), start=1):
            # Only a list of tools, which stands on its own, may set cooldowns.
            is_list = "[cooldowns]" in example
            file = parse_definition_file(
                example.encode(), Path(f"{page_name}, example {number}"), Level.DEFAULT if is_list else Level.USER
            )
            assert merge_definitions([file] if is_list else [default, file]).problems == ()
