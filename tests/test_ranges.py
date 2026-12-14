from __future__ import annotations

import pytest

from ream.core.models import ReamError
from ream.core.ranges import parse_page_ranges


def test_single_and_ranges() -> None:
    assert parse_page_ranges("1, 3-5, 8-end", 10) == [0, 2, 3, 4, 7, 8, 9]


def test_open_ended_and_dedup_preserves_order() -> None:
    assert parse_page_ranges("3-5, 4, 9-", 10) == [2, 3, 4, 8, 9]


def test_single_page_end_keyword() -> None:
    assert parse_page_ranges("end", 4) == [3]


@pytest.mark.parametrize(
    "bad",
    ["", "   ", "0", "-1", "5-2", "1-11", "11", "abc", "2-3-4", "1, ", ",2"],
)
def test_invalid_ranges_raise_ream_error(bad: str) -> None:
    with pytest.raises(ReamError) as exc:
        parse_page_ranges(bad, 10)
    assert exc.value.code == "INVALID_RANGE"
