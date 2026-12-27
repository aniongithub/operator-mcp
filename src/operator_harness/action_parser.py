"""Strict parser for UI-TARS output normalized to MOBILE_USE actions."""

import ast
from dataclasses import dataclass
import re

from operator_harness.types import DeviceAction, MobileActionName, Point, Size

_POINT_PATTERN = re.compile(r"^<point>(\d+)\s+(\d+)</point>$")
_BOX_PATTERN = re.compile(r"^\(\s*(\d+)\s*,\s*(\d+)\s*\)$")


class ActionParseError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ParsedModelStep:
    thought: str
    action: DeviceAction
    raw_response: str


def parse_mobile_use_response(
    response: str,
    frame_size: Size | None = None,
    coordinate_mode: str = "absolute-resized",
) -> ParsedModelStep:
    thought_match = re.search(r"Thought:\s*(.*?)\s*Action:", response, re.DOTALL)
    action_match = re.search(r"Action:\s*(.+?)\s*$", response, re.DOTALL)
    if action_match is None:
        action_match = re.search(
            r"((?:click|long_press|type|scroll|open_app|drag|press_home|"
            r"press_back|finished)\s*\([^\n]*\))\s*$",
            response,
        )
    if action_match is None:
        raise ActionParseError("UI-TARS response has no Action field")

    try:
        expression = ast.parse(action_match.group(1).strip(), mode="eval").body
    except SyntaxError as error:
        raise ActionParseError("UI-TARS action is not valid syntax") from error
    if not isinstance(expression, ast.Call) or not isinstance(expression.func, ast.Name):
        raise ActionParseError("UI-TARS action must be a direct function call")
    if expression.args:
        raise ActionParseError("UI-TARS actions require named arguments")

    try:
        name = MobileActionName(expression.func.id)
    except ValueError as error:
        raise ActionParseError("UI-TARS action is outside MOBILE_USE") from error

    arguments: dict[str, object] = {}
    for keyword in expression.keywords:
        if keyword.arg is None or keyword.arg in arguments:
            raise ActionParseError("UI-TARS action has invalid arguments")
        try:
            arguments[keyword.arg] = ast.literal_eval(keyword.value)
        except (ValueError, SyntaxError) as error:
            raise ActionParseError("UI-TARS action arguments must be literals") from error

    normalized = _normalize_arguments(
        name, arguments, frame_size, coordinate_mode
    )
    return ParsedModelStep(
        thought=thought_match.group(1).strip() if thought_match else "",
        action=DeviceAction(name=name, arguments=normalized),
        raw_response=response,
    )


def _normalize_arguments(
    name: MobileActionName,
    arguments: dict[str, object],
    frame_size: Size | None,
    coordinate_mode: str,
) -> dict[str, object]:
    if name in {MobileActionName.CLICK, MobileActionName.LONG_PRESS}:
        point = _point_argument(
            arguments,
            ("point", "start_box", "start_point"),
            frame_size,
            coordinate_mode,
        )
        return {"point": point}
    if name is MobileActionName.TYPE:
        _require_keys(arguments, {"content"})
        return {"content": _require_string(arguments["content"], "content")}
    if name is MobileActionName.SCROLL:
        direction = _require_string(arguments.get("direction"), "direction")
        if direction not in {"up", "down", "left", "right"}:
            raise ActionParseError("scroll direction is invalid")
        point = _point_argument(
            arguments,
            ("point", "start_box", "start_point"),
            frame_size,
            coordinate_mode,
            optional=True,
        )
        return {"point": point or Point(0.5, 0.5), "direction": direction}
    if name is MobileActionName.OPEN_APP:
        _require_keys(arguments, {"app_name"})
        return {"app_name": _require_string(arguments["app_name"], "app_name")}
    if name is MobileActionName.DRAG:
        if set(arguments) == {"start_point", "end_point"}:
            start = _parse_point(
                arguments["start_point"], frame_size, coordinate_mode
            )
            end = _parse_point(arguments["end_point"], frame_size, coordinate_mode)
        elif set(arguments) == {"start_box", "end_box"}:
            start = _parse_point(arguments["start_box"], frame_size, coordinate_mode)
            end = _parse_point(arguments["end_box"], frame_size, coordinate_mode)
        else:
            raise ActionParseError("drag arguments do not match a supported schema")
        return {"start_point": start, "end_point": end}
    if name in {MobileActionName.PRESS_HOME, MobileActionName.PRESS_BACK}:
        _require_keys(arguments, set())
        return {}
    if name is MobileActionName.FINISHED:
        _require_keys(arguments, {"content"})
        return {"content": _require_string(arguments["content"], "content")}
    raise ActionParseError("unsupported MOBILE_USE action")


def _point_argument(
    arguments: dict[str, object],
    names: tuple[str, ...],
    frame_size: Size | None,
    coordinate_mode: str,
    optional: bool = False,
) -> Point | None:
    allowed = set(names)
    unexpected = set(arguments) - allowed - ({"direction"} if optional else set())
    present = [name for name in allowed if name in arguments]
    if unexpected or len(present) > 1 or (not optional and len(present) != 1):
        raise ActionParseError("point arguments do not match a supported schema")
    if not present:
        return None
    return _parse_point(arguments[present[0]], frame_size, coordinate_mode)


def _parse_point(
    value: object, frame_size: Size | None, coordinate_mode: str
) -> Point:
    if not isinstance(value, str):
        raise ActionParseError("point must be a UI-TARS point string")
    text = value.strip()
    canonical_match = _POINT_PATTERN.fullmatch(text)
    model_match = _BOX_PATTERN.fullmatch(text)
    match = canonical_match or model_match
    if match is None:
        raise ActionParseError("point must use <point>x y</point> or (x,y)")
    x, y = (int(item) for item in match.groups())
    if coordinate_mode == "relative-1000" and model_match:
        if not 0 <= x <= 1000 or not 0 <= y <= 1000:
            raise ActionParseError("relative model coordinates must be within 0..1000")
        return Point(x=x / 1000, y=y / 1000)
    if canonical_match:
        if not 0 <= x <= 1000 or not 0 <= y <= 1000:
            raise ActionParseError("canonical point coordinates must be within 0..1000")
        return Point(x=x / 1000, y=y / 1000)
    if frame_size is None:
        if not 0 <= x <= 1050 or not 0 <= y <= 1050:
            raise ActionParseError("model box coordinates require the observed frame size")
        return Point(x=min(x, 1000) / 1000, y=min(y, 1000) / 1000)
    if not 0 <= x <= frame_size.width or not 0 <= y <= frame_size.height:
        raise ActionParseError("model box coordinates fall outside the observed frame")
    return Point(
        x=min(x, frame_size.width - 1) / max(frame_size.width - 1, 1),
        y=min(y, frame_size.height - 1) / max(frame_size.height - 1, 1),
    )


def _require_keys(arguments: dict[str, object], expected: set[str]) -> None:
    if set(arguments) != expected:
        raise ActionParseError("UI-TARS action arguments do not match the MOBILE_USE schema")


def _require_string(value: object, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise ActionParseError(f"{name} must be a non-empty string")
    return value
