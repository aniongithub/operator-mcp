from io import BytesIO

from PIL import Image

from operator_harness import (
    Frame,
    LocalUiTarsClient,
    ModelServiceConfig,
    Size,
)


def full_frame() -> Frame:
    image = Image.new("RGB", (1920, 1080), "black")
    data = BytesIO()
    image.save(data, format="JPEG")
    return Frame(data.getvalue(), Size(1920, 1080), "image/jpeg")


def test_verification_without_visible_evidence_cannot_pass(monkeypatch) -> None:
    client = LocalUiTarsClient(ModelServiceConfig())
    monkeypatch.setattr(client, "_complete", lambda *args, **kwargs: "yes")

    verification = client.verify("task", full_frame())

    assert verification.passed is False
    assert verification.reason == "Verifier supplied no visible evidence."
    client.close()
