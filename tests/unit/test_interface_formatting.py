from datetime import date

import pytest

from interface.formatting import format_release_date


@pytest.mark.parametrize(
    ("value", "precision", "expected"),
    [
        (date(2018, 1, 1), "year", "2018"),
        (date(2018, 5, 1), "month", "2018-05"),
        (date(2018, 5, 20), "day", "2018-05-20"),
        (date(2018, 1, 1), None, "2018 (precision unknown)"),
        (None, None, "date unknown"),
    ],
)
def test_format_release_date(value, precision, expected):
    assert format_release_date(value, precision) == expected


def test_invalid_precision_is_not_silently_displayed():
    with pytest.raises(ValueError, match="Unknown release date precision"):
        format_release_date(date(2018, 1, 1), "invalid")
