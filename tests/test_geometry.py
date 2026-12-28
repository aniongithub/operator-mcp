import pytest

from operator_harness import CoordinateAdapter, NormalizedPoint


def test_coordinate_adapter_maps_normalized_edges_without_overflow() -> None:
    adapter = CoordinateAdapter(1080, 2400)

    assert adapter.to_device(NormalizedPoint(0, 0)) == (0, 0)
    assert adapter.to_device(NormalizedPoint(0.5, 0.5)) == (540, 1200)
    assert adapter.to_device(NormalizedPoint(1, 1)) == (1079, 2399)


@pytest.mark.parametrize("value", [(-0.1, 0.5), (0.5, 1.1), (float("nan"), 0.5)])
def test_normalized_point_rejects_invalid_values(value) -> None:
    with pytest.raises(ValueError):
        NormalizedPoint(*value)
