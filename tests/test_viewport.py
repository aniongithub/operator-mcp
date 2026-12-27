from io import BytesIO

from PIL import Image

from operator_harness import (
    DeviceAction,
    ExperimentalAgentRunner,
    Frame,
    LocalUiTarsClient,
    MobileActionName,
    Point,
    Size,
)


def test_phone_view_crops_centered_486_by_1080_viewport() -> None:
    source = Image.new("RGB", (1920, 1080), "black")
    source.paste("white", (717, 0, 1203, 1080))
    data = BytesIO()
    source.save(data, format="JPEG")
    frame = Frame(data.getvalue(), Size(1920, 1080), "image/jpeg")

    cropped = LocalUiTarsClient.phone_view(frame)

    assert cropped.size == Size(486, 1080)
    assert cropped.viewport is not None
    assert cropped.viewport.left == 717


def test_model_point_maps_back_to_full_stream_space() -> None:
    source = Image.new("RGB", (1920, 1080), "black")
    data = BytesIO()
    source.save(data, format="JPEG")
    frame = Frame(data.getvalue(), Size(1920, 1080), "image/jpeg")
    model_frame = LocalUiTarsClient.phone_view(frame)

    action = ExperimentalAgentRunner._map_action_to_stream(
        DeviceAction(MobileActionName.CLICK, {"point": Point(0.5, 0.5)}),
        model_frame,
    )

    point = action.arguments["point"]
    assert point.x == (717 + 0.5 * 485) / 1919
    assert point.y == 0.5
