"""Integration tests for listing the tags of a git repository with the real git."""

from __future__ import annotations

import pytest
from perutzms_launcher.errors import UvError
from perutzms_launcher.git import list_tags


@pytest.mark.network
class TestRealGit:
    def test_lists_the_tags_of_a_public_repository(self) -> None:
        tags = list_tags("https://github.com/VaasuDevanS/cowsay-python", name="cowsay", verb="installed")

        assert {"v6.0", "v6.1"} <= set(tags)

    def test_reports_a_repository_that_cannot_be_reached(self) -> None:
        with pytest.raises(UvError, match="could not be reached"):
            list_tags("https://github.com/maxperutzlabs-ms/no-such-repository", name="cowsay", verb="installed")
