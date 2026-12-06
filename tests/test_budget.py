import pytest

from travelmate.budget import calculate_budget
from travelmate.tools.common import ToolError


def test_total_matches_hand_calculation():
    b = calculate_budget(2, 3, "INR", 40000, 12000, None, 9000)
    assert b["total_estimated"] == 48840


def test_line_items_add_up_to_total():
    b = calculate_budget(2, 3, "INR", 40000, 12000, None, 9000)
    assert sum(i["amount"] for i in b["items"]) == b["total_estimated"]


def test_over_budget_is_flagged():
    b = calculate_budget(2, 3, "INR", 40000, 12000, None, 9000)
    assert b["within_budget"] is False and b["remaining"] == -8840


def test_within_budget():
    assert calculate_budget(2, 3, "INR", 60000, 12000, 12000, 9000)["within_budget"] is True


def test_missing_return_flight_is_noted():
    b = calculate_budget(2, 3, "INR", 40000, 12000, None, 9000)
    assert any("assumed" in n for n in b["notes"])


def test_style_changes_the_cost():
    cheap = calculate_budget(2, 3, "INR", 40000, 12000, 12000, 9000, style="budget")
    rich = calculate_budget(2, 3, "INR", 40000, 12000, 12000, 9000, style="comfort")
    assert cheap["total_estimated"] < rich["total_estimated"]


def test_numbers_sent_as_text_are_accepted():
    b = calculate_budget("2", "3", "INR", "40000", "12000", None, "9000")
    assert b["total_estimated"] == 48840


def test_bad_inputs_are_rejected():
    with pytest.raises(ToolError):
        calculate_budget(2, 3, "XYZ", 40000, 12000)
    with pytest.raises(ToolError):
        calculate_budget(0, 3, "INR", 40000, 12000)