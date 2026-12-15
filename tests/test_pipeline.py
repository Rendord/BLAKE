"""Whole-pipeline behaviour: timeline -> applyOperations -> pixels.

Goldens pin full pipelines on the frozen base image. The property tests need no goldens:
they assert that what you see depends only on the *list of ops and cursor*, never on the
sequence of inserts/removes that produced it (this is the class of bug found by hand).
"""
import random

import numpy as np
import pytest
from conftest import (
    build_timeline,
    cursor_position,
    insert,
    remove,
    render,
    strengths,
)
from PyQt6.QtGui import QImage

from viewer.opencv_worker import matLikeToQImage

T, I = ("Threshold",), ("Invert",)
O13 = ("Morph Open", {"kernel_size": 13})
C3 = ("Morph Close", {"kernel_size": 3})
O3 = ("Morph Open", {"kernel_size": 3})

PIPELINES = {
    "pipe_threshold_open13": [T, O13],
    "pipe_threshold_invert_close3": [T, I, C3],
    "pipe_invert_threshold": [I, T],
    "pipe_close3_x3_stack": [C3, C3, C3],
    "pipe_open3_x2_stack": [O3, O3],
    "pipe_threshold_x3_stack": [T, T, T],
    "pipe_close_threshold_close": [C3, T, C3],
    "pipe_threshold_open_threshold": [T, O3, T],   # second Threshold must NOT inherit strength
    "pipe_long_mixed": [T, I, O3, C3, C3, I, T, T, O3],
}


@pytest.mark.parametrize("name", PIPELINES)
def test_pipeline_golden(name, base_rgb, golden):
    golden(name, render(build_timeline(PIPELINES[name]), base_rgb))


def test_empty_timeline_returns_input_unchanged(base_rgb):
    assert np.array_equal(render(build_timeline([]), base_rgb), base_rgb)


def test_double_invert_is_identity(base_rgb):
    assert np.array_equal(render(build_timeline([I, I]), base_rgb), base_rgb)


def test_cursor_in_the_past_shows_the_past(base_rgb):
    tl = build_timeline([T, I, C3])
    prefix = build_timeline([T])
    tl.descend(); tl.descend()
    assert np.array_equal(render(tl, base_rgb), render(prefix, base_rgb))


def test_every_cursor_position_matches_fresh_prefix(base_rgb):
    ops = PIPELINES["pipe_long_mixed"]
    tl = build_timeline(ops)
    for k in range(len(ops), -1, -1):
        assert cursor_position(tl) == k
        assert np.array_equal(render(tl, base_rgb), render(build_timeline(ops[:k]), base_rgb)), f"prefix {k}"
        tl.descend() if k else None


def test_render_does_not_mutate_cached_base(base_rgb):
    before = base_rgb.copy()
    render(build_timeline(PIPELINES["pipe_long_mixed"]), base_rgb)
    assert np.array_equal(base_rgb, before)


def test_render_is_deterministic(base_rgb):
    tl = build_timeline(PIPELINES["pipe_long_mixed"])
    assert np.array_equal(render(tl, base_rgb), render(tl, base_rgb))


# ---------------------------------------------------- history independence
POOL = [T, I, O3, C3, O13]


def _specs(tl):
    out, n = [], tl.tail
    while n.next is not None:
        n = n.next
        out.append(n.op)
    return out


@pytest.mark.parametrize("seed", range(150))
def test_random_edit_session_equals_fresh_build(seed, base_rgb):
    """After any insert/remove/up/down session, state == a timeline built from scratch."""
    rng = random.Random(seed)
    tl = build_timeline([])
    for _ in range(14):
        action = rng.choice(["ins", "ins", "rem", "up", "down"])
        if action == "ins":
            insert(tl, rng.choice(POOL))
        elif action == "rem":
            remove(tl)
        elif action == "up":
            tl.ascend()
        else:
            tl.descend()

        ops = _specs(tl)
        fresh = build_timeline([(o.label, {k: v for k, v in vars(o).items()}) for o in ops])
        for _ in range(len(ops) - cursor_position(tl)):
            fresh.descend()

        assert strengths(tl) == strengths(fresh), f"strengths after {action}"
        assert np.array_equal(render(tl, base_rgb), render(fresh, base_rgb)), f"pixels after {action}"
        assert tl.current.history_hash == fresh.current.history_hash


# ------------------------------------------------------------ QImage bridge
def test_qimage_roundtrip_rgb(base_rgb):
    q = matLikeToQImage(base_rgb)
    assert q.format() == QImage.Format.Format_RGB888
    assert (q.width(), q.height()) == (base_rgb.shape[1], base_rgb.shape[0])
    back = np.frombuffer(q.constBits().asarray(q.sizeInBytes()), dtype=np.uint8)
    back = back.reshape(q.height(), q.bytesPerLine())[:, : q.width() * 3].reshape(q.height(), q.width(), 3)
    assert np.array_equal(back, base_rgb)


def test_qimage_roundtrip_gray_after_threshold(base_rgb):
    gray = render(build_timeline([T]), base_rgb)
    q = matLikeToQImage(gray)
    assert q.format() == QImage.Format.Format_Grayscale8
    back = np.frombuffer(q.constBits().asarray(q.sizeInBytes()), dtype=np.uint8)
    back = back.reshape(q.height(), q.bytesPerLine())[:, : q.width()]
    assert np.array_equal(back, gray)
