import json
from pathlib import Path

from PIL import Image, ImageDraw
import pytest

from operator_harness.cursor_detection import (
    CursorTemplate,
    detect_green_cursor,
)


FIXTURES = Path(__file__).parent / "fixtures"
METADATA = json.loads((FIXTURES / "green_cursor.json").read_text())
TEMPLATE_IMAGE = Image.open(FIXTURES / "green_cursor.png").convert("RGBA")
TEMPLATE = CursorTemplate.load(
    FIXTURES / "green_cursor.png", tuple(METADATA["hotspot"])
)

TARGETS = (
    (0.5, 0.5),
    (0.1, 0.1),
    (0.9, 0.1),
    (0.9, 0.9),
    (0.1, 0.9),
    (0.5, 0.1),
    (0.9, 0.5),
    (0.5, 0.9),
    (0.1, 0.5),
)


@pytest.mark.parametrize(("normalized_x", "normalized_y"), TARGETS)
def test_detects_extracted_cursor_hotspot_at_confirmed_targets(
    normalized_x: float, normalized_y: float
) -> None:
    image = Image.new("RGB", (486, 1080), (24, 28, 32))
    draw = ImageDraw.Draw(image)
    draw.rectangle((30, 200, 80, 240), fill=(40, 190, 65))
    draw.ellipse((390, 700, 440, 750), fill=(60, 170, 80))
    expected_x = round(normalized_x * (image.width - 1))
    expected_y = round(normalized_y * (image.height - 1))
    left = expected_x - TEMPLATE.hotspot[0]
    top = expected_y - TEMPLATE.hotspot[1]
    image.paste(TEMPLATE_IMAGE, (left, top), TEMPLATE_IMAGE)

    detection = detect_green_cursor(image, TEMPLATE)

    assert detection.score >= 0.99
    assert abs(detection.hotspot_x - expected_x) <= 1
    assert abs(detection.hotspot_y - expected_y) <= 1


def test_rejects_green_distractors_without_cursor_shape() -> None:
    image = Image.new("RGB", (486, 1080), (24, 28, 32))
    ImageDraw.Draw(image).rectangle((30, 200, 80, 240), fill=(40, 190, 65))

    with pytest.raises(ValueError, match="did not match"):
        detect_green_cursor(image, TEMPLATE)
