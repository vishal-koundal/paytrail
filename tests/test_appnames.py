import pytest

from app.appnames import normalize_app, only_brand, shown_on_screen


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


@pytest.mark.parametrize(
    "app,brands,expected",
    [
        ("gpay", "Google Pay", True),
        ("gpay", "G Pay; HDFC Bank", True),
        ("phonepe", "PhonePe; YES BANK", True),
        ("gpay", "AXIS BANK", False),
        ("paytm", "", False),
        ("gpay", None, False),
        ("Axis Bank", "AXIS BANK", True),
    ],
)
def test_shown_on_screen(app, brands, expected):
    assert shown_on_screen(app, brands) is expected


@pytest.mark.parametrize(
    "brands,expected",
    [
        ("AXIS BANK", "AXIS BANK"),
        ("Axis Bank; AXIS BANK", "AXIS BANK"),
        ("Google Pay", "gpay"),
        ("AXIS BANK; YES BANK", None),
        ("", None),
        (None, None),
    ],
)
def test_only_brand(brands, expected):
    assert only_brand(brands) == expected
