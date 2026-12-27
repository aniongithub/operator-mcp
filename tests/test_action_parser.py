import pytest

from operator_harness import (
    ActionParseError,
    MobileActionName,
    Point,
    Size,
    parse_mobile_use_response,
)


@pytest.mark.parametrize(
    ("source", "name", "arguments"),
    [
        ("click(point='<point>100 200</point>')", MobileActionName.CLICK, {"point": Point(0.1, 0.2)}),
        ("click(start_box='(792,1002)')", MobileActionName.CLICK, {"point": Point(0.792, 1.0)}),
        ("click(start_point='(143,688)')", MobileActionName.CLICK, {"point": Point(0.143, 0.688)}),
        ("long_press(point='<point>300 400</point>')", MobileActionName.LONG_PRESS, {"point": Point(0.3, 0.4)}),
        ("type(content='hello')", MobileActionName.TYPE, {"content": "hello"}),
        ("scroll(point='<point>500 600</point>', direction='down')", MobileActionName.SCROLL, {"point": Point(0.5, 0.6), "direction": "down"}),
        ("open_app(app_name='YouTube')", MobileActionName.OPEN_APP, {"app_name": "YouTube"}),
        ("drag(start_point='<point>100 200</point>', end_point='<point>700 800</point>')", MobileActionName.DRAG, {"start_point": Point(0.1, 0.2), "end_point": Point(0.7, 0.8)}),
        ("press_home()", MobileActionName.PRESS_HOME, {}),
        ("press_back()", MobileActionName.PRESS_BACK, {}),
        ("finished(content='results visible')", MobileActionName.FINISHED, {"content": "results visible"}),
    ],
)
def test_parser_accepts_only_official_mobile_use_actions(source, name, arguments) -> None:
    parsed = parse_mobile_use_response(f"Thought: next\nAction: {source}")

    assert parsed.action.name is name
    assert dict(parsed.action.arguments) == arguments


def test_parser_normalizes_model_boxes_against_the_observed_frame() -> None:
    parsed = parse_mobile_use_response(
        "Thought: tap\nAction: click(start_box='(960,540)')",
        Size(width=1920, height=1080),
    )

    point = parsed.action.arguments["point"]
    assert point.x == pytest.approx(960 / 1919)
    assert point.y == pytest.approx(540 / 1079)


def test_parser_accepts_older_2b_unlabelled_relative_dialect() -> None:
    parsed = parse_mobile_use_response(
        "Thought: open it\nclick(start_point='(143,688)')",
        Size(width=486, height=1080),
        coordinate_mode="relative-1000",
    )

    assert parsed.action.arguments["point"] == Point(0.143, 0.688)


@pytest.mark.parametrize(
    "source",
    [
        "tap(point='<point>1 2</point>')",
        "click(point='<point>1001 2</point>')",
        "click(point='<point>1 2</point>', extra='x')",
        "__import__('os').system('echo nope')",
    ],
)
def test_parser_rejects_non_mobile_or_unsafe_actions(source: str) -> None:
    with pytest.raises(ActionParseError):
        parse_mobile_use_response(f"Thought: no\nAction: {source}")
