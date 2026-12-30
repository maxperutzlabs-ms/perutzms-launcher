"""Unit tests for the release cooldown."""

from __future__ import annotations

import pytest
from perutzms_launcher.cooldown import (
    Cooldowns,
    PackageCooldown,
    choose_package_cooldown,
    combine_cooldowns,
    list_package_cooldowns,
)


class TestCombineCooldowns:
    @pytest.mark.parametrize(
        ("listed", "chosen", "expected"),
        [
            ({}, {}, {"perutzms-launcher": 1}),
            (
                {"rawtrace-qc": 1, "xlsxpress": 1},
                {"RawTrace_QC": 3},
                {"perutzms-launcher": 1, "rawtrace-qc": 3, "xlsxpress": 1},
            ),
            ({"PerutzMS.Launcher": 2}, {}, {"perutzms-launcher": 2}),
            ({"perutzms-launcher": 2}, {"perutzms-launcher": 0}, {"perutzms-launcher": 0}),
        ],
        ids=["launcher-default", "user-before-list", "list-before-launcher", "user-before-all"],
    )
    def test_higher_source_wins_per_package_whatever_the_spelling(
        self, listed: dict[str, int], chosen: dict[str, int], expected: dict[str, int]
    ) -> None:
        assert combine_cooldowns(7, listed, chosen) == Cooldowns(general=7, packages=expected)


class TestListPackageCooldowns:
    def test_tells_defaults_from_the_users_choices(self) -> None:
        packages = list_package_cooldowns({"XlsxPress": 2}, {"xlsxpress": 5, "profasta": 0})

        assert packages == (
            PackageCooldown("perutzms-launcher", days=1, default=1, chosen=False),
            PackageCooldown("profasta", days=0, default=None, chosen=True),
            PackageCooldown("xlsxpress", days=5, default=2, chosen=True),
        )


class TestChoosePackageCooldown:
    @pytest.mark.parametrize(
        ("name", "days", "expected"),
        [
            ("ProFasta", 3, {"xlsxpress": 5, "profasta": 3}),
            ("xlsxpress", 0, {"xlsxpress": 0}),
            ("XlsxPress", 2, {}),
        ],
        ids=["new-package", "other-value", "default-is-not-kept"],
    )
    def test_changes_one_package(self, name: str, days: int, expected: dict[str, int]) -> None:
        assert choose_package_cooldown({"xlsxpress": 2}, {"xlsxpress": 5}, name, days) == expected


class TestCooldowns:
    @pytest.mark.parametrize(
        ("general", "expected"),
        [(7, ["--exclude-newer", "7 days"]), (0, ["--exclude-newer", "false"]), (None, [])],
        ids=["days", "no-cooldown", "not-set"],
    )
    def test_arguments_always_name_the_packages(self, general: int | None, expected: list[str]) -> None:
        cooldowns = Cooldowns(general=general, packages={"xlsxpress": 1, "profasta": 0})

        assert cooldowns.arguments() == [
            *expected,
            "--exclude-newer-package",
            "xlsxpress=1 days",
            "--exclude-newer-package",
            "profasta=false",
        ]
