"""Strict parser for the UI-TARS MOBILE_USE action language."""

import ast
from dataclasses import dataclass
import re

from operator_harness.types import DeviceAction, MobileActionName, Point


_POINT_PATTERN = re.compile(r"^<point>(\d+)\s+(\d+)</point>$")


class ActionParseError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ParsedModelStep:
    thought: str
    action: DeviceAction
    raw_response: str


def parse_mobile_use_response(response: str) -> ParsedModelStep:
    thought_match = re.search(r"Thought:\s*(.*?)\s*Action:", response, re.DOTALL)
    action_match = re.search(r"Action:\s*(.+?)\s*$", response, re.DOTALL)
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

    normalized = _normalize_arguments(name, arguments)
    return ParsedModelStep(
        thought=thought_match.group(1).strip() if thought_match else "",
        action=DeviceAction(name=name, arguments=normalized),
        raw_response=response,
    )


def _normalize_arguments(
    name: MobileActionName, arguments: dict[str, object]
) -> dict[str, object]:
    if name in {MobileActionName.CLICK, MobileActionName.LONG_PRESS}:
        _require_keys(arguments, {"point"})
        return {"point": _parse_point(arguments["point"])}
    if name is MobileActionName.TYPE:
        _require_keys(arguments, {"content"})
        return {"content": _require_string(arguments["content"], "content")}
    if name is MobileActionName.SCROLL:
        _require_keys(arguments, {"point", "direction"})
        direction = _require_string(arguments["direction"], "direction")
        if direction not in {"up", "down", "left", "right"}:
            raise ActionParseError("scroll direction is invalid")
        return {"point": _parse_point(arguments["point"]), "direction": direction}
    if name is MobileActionName.OPEN_APP:
        _require_keys(arguments, {"app_name"})
        return {"app_name": _require_string(arguments["app_name"], "app_name")}
    if name is MobileActionName.DRAG:
        _require_keys(arguments, {"start_point", "end_point"})
        return {
            "start_point": _parse_point(arguments["start_point"]),
            "end_point": _parse_point(arguments["end_point"]),
        }
    if name in {MobileActionName.PRESS_HOME, MobileActionName.PRESS_BACK}:
        _require_keys(arguments, set())
        return {}
    if name is MobileActionName.FINISHED:
        _require_keys(arguments, {"content"})
        return {"content": _require_string(arguments["content"], "content")}
    raise ActionParseError("unsupported MOBILE_USE action")


def _parse_point(value: object) -> Point:
    if not isinstance(value, str):
        raise ActionParseError("point must be a UI-TARS point string")
    match = _POINT_PATTERN.fullmatch(value.strip())
    if match is None:
        raise ActionParseError("point must use <point>x y</point>")
    x, y = (int(item) for item in match.groups())
    if not 0 <= x <= 1000 or not 0 <= y <= 1000:
        raise ActionParseError("point coordinates must be within 0..1000")
    return Point(x=x / 1000, y=y / 1000)


def _require_keys(arguments: dict[str, object], expected: set[str]) -> None:
    if set(arguments) != expected:
        raise ActionParseError("UI-TARS action arguments do not match the MOBILE_USE schema")


def _require_string(value: object, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise ActionParseError(f"{name} must be a non-empty string")
    return value
