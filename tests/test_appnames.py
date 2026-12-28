import pytest

from app.appnames import normalize_app


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Google Pay", "gpay"),
        ("GPay", "gpay"),
        ("PhonePe", "phonepe"),
        (" HDFC  Bank ", "HDFC Bank"),
        ("Bank, Ltd", "Bank Ltd"),
        ("other", None),
        ("", None),
        (None, None),
    ],
)
def test_normalize_app(raw, expected):
    assert normalize_app(raw) == expected
