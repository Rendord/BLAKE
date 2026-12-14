"""Shared fixtures.

Golden-file workflow
--------------------
`golden(name, array)` compares `array` pixel-for-pixel with tests/golden/<name>.png.
  * Missing/mismatching golden -> test fails.
  * `pytest --update-golden` rewrites goldens from the CURRENT code. Only do this
    after eyeballing the PNGs (and `git diff --stat tests/golden`): a regenerated
    golden blesses whatever the code does today, bugs included.
"""
from __future__ import annotations

import contextlib
import io
import types
from pathlib import Path

import cv2
import numpy as np
import pytest

from viewer.operations import VisOp
from viewer.opencv_worker import OpenCVWorker
from viewer.panelsession import OperationTimeline

HERE = Path(__file__).parent
GOLDEN_DIR = HERE / "golden"


def pytest_addoption(parser):
    parser.addoption("--update-golden", action="store_true", help="rewrite golden PNGs from current output")


# ---------------------------------------------------------------- images
@pytest.fixture(scope="session")
def base_rgb() -> np.ndarray:
    """The frozen 48x64 RGB input (what read_jp2 would hand to the pipeline)."""
    bgr = cv2.imread(str(HERE / "fixtures" / "base_rgb.png"), cv2.IMREAD_COLOR)
    assert bgr is not None, "tests/fixtures/base_rgb.png missing - run tests/make_base_image.py"
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


def _to_png_layout(a: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(a, cv2.COLOR_RGB2BGR) if a.ndim == 3 and a.shape[2] == 3 else a


@pytest.fixture
def golden(request):
    update = request.config.getoption("--update-golden")

    def check(name: str, actual: np.ndarray) -> None:
        path = GOLDEN_DIR / f"{name}.png"
        actual = np.ascontiguousarray(actual)
        if update:
            GOLDEN_DIR.mkdir(exist_ok=True)
            cv2.imwrite(str(path), _to_png_layout(actual))
            return
        if not path.exists():
            pytest.fail(f"no golden for '{name}'. Inspect output, then run pytest --update-golden")
        flag = cv2.IMREAD_COLOR if actual.ndim == 3 else cv2.IMREAD_GRAYSCALE
        expected = cv2.imread(str(path), flag)
        if actual.ndim == 3:
            expected = cv2.cvtColor(expected, cv2.COLOR_BGR2RGB)
        assert actual.shape == expected.shape, f"{name}: shape {actual.shape} != golden {expected.shape}"
        assert actual.dtype == expected.dtype
        diff = np.count_nonzero(actual != expected)
        assert diff == 0, f"{name}: {diff} pixels differ from golden"

    return check


# -------------------------------------------------------------- timelines
OpSpec = tuple  # ("Threshold",) or ("Morph Open", {"kernel_size": 5})


def make_op(spec: OpSpec) -> VisOp:
    label, *rest = spec
    return VisOp.create(label, **(rest[0] if rest else {}))


def build_timeline(specs: list[OpSpec]) -> OperationTimeline:
    """Append ops one after another, the way a user would at the end of the timeline."""
    tl = OperationTimeline()
    with contextlib.redirect_stdout(io.StringIO()):  # insertNode prints debug hashes
        for spec in specs:
            tl.insertNode(make_op(spec))
            tl.ascend()
    return tl


def insert(tl: OperationTimeline, spec: OpSpec) -> None:
    """Insert at the cursor and move onto the new node (== OpenCVController.insertOperation)."""
    with contextlib.redirect_stdout(io.StringIO()):
        tl.insertNode(make_op(spec))
    tl.ascend()


def remove(tl: OperationTimeline) -> None:
    with contextlib.redirect_stdout(io.StringIO()):
        tl.removeCurrent()


def op_names(tl: OperationTimeline) -> list[str]:
    out, n = [], tl.tail
    while n.next is not None:
        n = n.next
        out.append(n.op.label)
    return out


def strengths(tl: OperationTimeline) -> list[int]:
    out, n = [], tl.tail
    while n.next is not None:
        n = n.next
        out.append(n.strength)
    return out


def cursor_position(tl: OperationTimeline) -> int:
    n, i = tl.tail, 0
    while n is not tl.current:
        n, i = n.next, i + 1
    return i


def render(tl: OperationTimeline, img: np.ndarray) -> np.ndarray:
    """Run the real pipeline (OpenCVWorker.applyOperations) without Qt threads."""
    worker = OpenCVWorker.__new__(OpenCVWorker)  # skip QObject/thread setup
    worker.controller = types.SimpleNamespace(timeline=tl)
    return worker.applyOperations(img, tl.current.history_hash)


@pytest.fixture
def worker_for():
    def make(tl):
        w = OpenCVWorker.__new__(OpenCVWorker)
        w.controller = types.SimpleNamespace(timeline=tl)
        return w

    return make
