"""Single operations. Two tiers:

1. Hand-computed micro arrays: the expected values are worked out on paper, so these
   are independent of the implementation (this is what protects against blessing a bug).
2. Golden PNGs on the frozen base image for each op (and its strength variants).
"""
import numpy as np
import pytest

from viewer.operations import InvertOp, MorphCloseOp, MorphOpenOp, ThresholdOp, VisOp

from conftest import build_timeline, render


# ------------------------------------------------------------ hand computed
def test_invert_is_255_minus_pixel():
    img = np.array([[0, 255], [100, 1]], dtype=np.uint8)
    assert InvertOp().apply(img, 1).tolist() == [[255, 0], [155, 254]]


def test_invert_twice_is_identity(base_rgb):
    op = InvertOp()
    assert np.array_equal(op.apply(op.apply(base_rgb, 1), 1), base_rgb)


def test_invert_ignores_strength(base_rgb):
    assert np.array_equal(InvertOp().apply(base_rgb, 1), InvertOp().apply(base_rgb, 7))


def test_threshold_boundary_is_strictly_greater_than():
    img = np.array([[127, 128, 129]], dtype=np.uint8)
    assert ThresholdOp(threshold_value=128).apply(img, 1).tolist() == [[0, 0, 255]]


def test_threshold_rgb_input_becomes_2d_gray():
    img = np.zeros((2, 2, 3), dtype=np.uint8)
    img[0, 0] = (255, 255, 255)
    out = ThresholdOp().apply(img, 1)
    assert out.shape == (2, 2)
    assert out.tolist() == [[255, 0], [0, 0]]


def test_threshold_output_is_binary(base_rgb):
    assert set(np.unique(ThresholdOp().apply(base_rgb, 1))) <= {0, 255}


def test_threshold_strength_raises_cutoff():
    img = np.array([[128, 129, 154, 155, 156]], dtype=np.uint8)
    assert ThresholdOp().apply(img, 1).tolist() == [[0, 255, 255, 255, 255]]      # cutoff 128
    assert ThresholdOp().apply(img, 2).tolist() == [[0, 0, 0, 255, 255]]          # cutoff 128*1.1**2 = 154.88


def test_threshold_strength_cutoff_is_geometric():
    # strength s>1 -> cutoff 128*1.1**s ; probe both sides of the 3 -> 170.35 cutoff
    img = np.array([[170, 172]], dtype=np.uint8)
    assert ThresholdOp().apply(img, 3).tolist() == [[0, 255]]


def _blob(size=9):
    return np.zeros((size, size), dtype=np.uint8)


def test_open_removes_single_pixel_keeps_block():
    img = _blob()
    img[1, 1] = 255            # speck
    img[4:7, 4:7] = 255        # 3x3 block
    out = MorphOpenOp(kernel_size=3).apply(img, 1)
    assert out[1, 1] == 0
    assert np.array_equal(out[4:7, 4:7], np.full((3, 3), 255))
    assert np.count_nonzero(out) == 9


def test_close_fills_single_pixel_hole():
    img = np.full((9, 9), 255, dtype=np.uint8)
    img[4, 4] = 0
    out = MorphCloseOp(kernel_size=3).apply(img, 1)
    assert np.all(out[2:7, 2:7] == 255)


def test_open_is_anti_extensive_close_is_extensive(base_rgb):
    g = base_rgb[..., 0]
    assert np.all(MorphOpenOp(5).apply(g, 1) <= g)
    assert np.all(MorphCloseOp(5).apply(g, 1) >= g)


def test_open_strength_is_iteration_count():
    # cv2 runs N erosions then N dilations. 5x5 block, 3x3 kernel (each erosion eats 1px/side):
    #   N=1: 5->3->5 intact | N=2: 5->3->1->3->5 intact | N=3: 5->3->1->0, nothing left
    img = _blob(11)
    img[3:8, 3:8] = 255
    assert np.array_equal(MorphOpenOp(3).apply(img, 1), img)
    assert np.array_equal(MorphOpenOp(3).apply(img, 2), img)
    assert not MorphOpenOp(3).apply(img, 3).any()


# --------------------------------------------------------------- registry
def test_registry_labels():
    assert set(VisOp.registry) == {"Threshold", "Morph Open", "Morph Close", "Invert"}


def test_create_passes_kwargs():
    op = VisOp.create("Morph Open", kernel_size=13)
    assert isinstance(op, MorphOpenOp) and op.kernel_size == 13


def test_create_unknown_label_raises():
    with pytest.raises(KeyError):
        VisOp.create("Nope")


@pytest.mark.parametrize("a, b, same", [
    (ThresholdOp(100), ThresholdOp(100), True),
    (ThresholdOp(100), ThresholdOp(101), False),
    (MorphOpenOp(3), MorphOpenOp(3), True),
    (MorphOpenOp(3), MorphOpenOp(5), False),
    (MorphOpenOp(3), MorphCloseOp(3), False),   # same params, different op
    (InvertOp(), InvertOp(), True),
    (InvertOp(), ThresholdOp(), False),
])
def test_signature(a, b, same):
    assert (a.signature() == b.signature()) is same


def test_ops_do_not_mutate_input(base_rgb):
    before = base_rgb.copy()
    for op in (ThresholdOp(), MorphOpenOp(5), MorphCloseOp(5), InvertOp()):
        op.apply(base_rgb, 2)
    assert np.array_equal(base_rgb, before)


# ----------------------------------------------------------------- goldens
SINGLE = {
    "op_invert": [("Invert",)],
    "op_threshold": [("Threshold",)],
    "op_open3": [("Morph Open", {"kernel_size": 3})],
    "op_open13": [("Morph Open", {"kernel_size": 13})],
    "op_close3": [("Morph Close", {"kernel_size": 3})],
    "op_close13": [("Morph Close", {"kernel_size": 13})],
}


@pytest.mark.parametrize("name", SINGLE)
def test_single_op_golden(name, base_rgb, golden):
    golden(name, render(build_timeline(SINGLE[name]), base_rgb))
