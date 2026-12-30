"""Unit tests for picking entries out of the changelog."""

from __future__ import annotations

import pytest
from perutzms_launcher.changelog import select_entries

CHANGELOG = """# Changelog

## [Unreleased]

- Not released.

## [0.9.0] - 2026-03-01

- Nine.

## [0.10.0] - 2026-04-01

### Added

- Ten.

## Notes

- Not a version.

## [next one]

- Not readable.

## [0.8.0] - 2026-01-01

- Eight.
"""

NINE = "## [0.9.0] - 2026-03-01\n\n- Nine."
TEN = "## [0.10.0] - 2026-04-01\n\n### Added\n\n- Ten."


class TestSelectEntries:
    @pytest.mark.parametrize(
        ("running", "offered", "expected"),
        [
            ("0.8.0", "0.10.0", f"{TEN}\n\n{NINE}"),
            ("0.8.0", "0.9", NINE),
            ("0.10.0", "0.11.0", ""),
        ],
        ids=["skipped-version", "up-to-offered", "no-entry"],
    )
    def test_returns_entries_after_running_up_to_offered_version_newest_first(
        self, running: str, offered: str, expected: str
    ) -> None:
        assert select_entries(CHANGELOG, running, offered) == expected
