"""Coordinate conversion at the model/device boundary."""

import math
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class NormalizedPoint:
    x: float
    y: float

    def __post_init__(self) -> None:
        if not all(math.isfinite(value) and 0 <= value <= 1 for value in (self.x, self.y)):
            raise ValueError("normalized coordinates must be finite values within 0..1")


@dataclass(frozen=True, slots=True)
class CoordinateAdapter:
    width: int
    height: int

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError("coordinate space dimensions must be positive")

    def to_device(self, point: NormalizedPoint) -> tuple[int, int]:
        return (
            min(math.floor(point.x * self.width), self.width - 1),
            min(math.floor(point.y * self.height), self.height - 1),
        )
