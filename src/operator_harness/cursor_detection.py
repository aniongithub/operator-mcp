"""Deterministic detection of the NanoKVM green cursor sprite."""

from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from operator_harness.types import Point


@dataclass(frozen=True, slots=True)
class CursorTemplate:
    size: tuple[int, int]
    hotspot: tuple[int, int]
    mask: frozenset[tuple[int, int]]

    @classmethod
    def load(
        cls, image_path: Path, hotspot: tuple[int, int]
    ) -> "CursorTemplate":
        image = Image.open(image_path).convert("RGBA")
        mask = frozenset(
            (x, y)
            for y in range(image.height)
            for x in range(image.width)
            if image.getpixel((x, y))[3] > 0
        )
        if not mask:
            raise ValueError("cursor template mask is empty")
        return cls(image.size, hotspot, mask)


@dataclass(frozen=True, slots=True)
class CursorDetection:
    hotspot_x: int
    hotspot_y: int
    template_left: int
    template_top: int
    score: float

    def normalized(self, width: int, height: int) -> Point:
        return Point(
            self.hotspot_x / max(width - 1, 1),
            self.hotspot_y / max(height - 1, 1),
        )


def is_cursor_green(color: tuple[int, int, int]) -> bool:
    red, green, blue = color
    return (
        green >= 120
        and green >= red * 1.35
        and green >= blue * 1.2
        and green - max(red, blue) >= 35
    )


def detect_green_cursor(
    image: Image.Image,
    template: CursorTemplate,
    minimum_score: float = 0.75,
) -> CursorDetection:
    rgb = image.convert("RGB")
    green_pixels = {
        (x, y)
        for y in range(rgb.height)
        for x in range(rgb.width)
        if is_cursor_green(rgb.getpixel((x, y)))
    }
    if not green_pixels:
        raise ValueError("green cursor not found")

    candidates: set[tuple[int, int]] = set()
    hotspot_x, hotspot_y = template.hotspot
    for x, y in green_pixels:
        for tx, ty in template.mask:
            if abs(tx - hotspot_x) <= 3 and abs(ty - hotspot_y) <= 3:
                candidates.add((x - tx, y - ty))

    best: CursorDetection | None = None
    for left, top in candidates:
        if (
            left < 0
            or top < 0
            or left + template.size[0] > rgb.width
            or top + template.size[1] > rgb.height
        ):
            continue
        translated = {(left + x, top + y) for x, y in template.mask}
        local_green = {
            (x, y)
            for x, y in green_pixels
            if left <= x < left + template.size[0]
            and top <= y < top + template.size[1]
        }
        intersection = len(translated & local_green)
        union = len(translated | local_green)
        score = intersection / union if union else 0
        if best is None or score > best.score:
            best = CursorDetection(
                hotspot_x=left + hotspot_x,
                hotspot_y=top + hotspot_y,
                template_left=left,
                template_top=top,
                score=score,
            )
    if best is None or best.score < minimum_score:
        raise ValueError(
            f"green cursor template did not match (best score "
            f"{best.score if best else 0:.3f})"
        )
    return best
