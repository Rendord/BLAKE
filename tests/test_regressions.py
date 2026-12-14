"""One test per bug found by hand. Each pins the invariant that was violated, not the repro steps."""
import threading

import numpy as np
import pytest

from conftest import build_timeline, cursor_position, insert, remove, render, strengths

T, I = ("Threshold",), ("Invert",)
O, C = ("Morph Open",), ("Morph Close",)


# ---- Bug 1: "last node in the timeline becomes threshold" -------------------------
# calculateStrength() only ever raised a node's strength; it never reset it when the
# node's predecessor stopped being the same op type. After inserting/removing in front of
# a node, its stale strength (>1) changed what it rendered (Threshold cutoff = 128*1.1**s,
# Morph iterations = s) even though it no longer continues a stack.
def test_strength_resets_when_stack_is_broken_by_insert():
    tl = build_timeline([T, T])            # strengths 1, 2
    tl.descend()                           # on first Threshold
    insert(tl, I)                          # T, I, T  -> last T must be 1 again
    assert strengths(tl) == [1, 1, 1]


def test_strength_resets_when_stack_head_removed():
    tl = build_timeline([T, T, T])
    tl.descend(); tl.descend()             # first Threshold
    remove(tl)                             # remaining stack of two
    assert strengths(tl) == [1, 2]


def test_removing_head_of_threshold_stack_renders_same_as_fresh_build(base_rgb):
    # Found by fuzzing (history-independence): Close, Invert, Threshold, Threshold, remove the first
    # Threshold. The survivor kept strength 2 and thresholded at 128*1.1**2 instead of 128.
    tl = build_timeline([C, I, T, T])
    tl.descend()                           # first Threshold
    remove(tl)
    fresh = build_timeline([C, I, T])
    assert np.array_equal(render(tl, base_rgb), render(fresh, base_rgb))


# ---- Bug 2: remove everything -> UI frozen on last image ---------------------------
# applyOperations() walks from the root until node.history_hash == target and has no exit
# when the end of the chain is reached without a match (the removed node's hash is gone, or
# the worker holds a node that was just detached with next=None). The worker thread then
# spins forever in `while`, and with 2 workers both die -> no more renders: "can't move
# between pages or insert operations".
def _runs_to_completion(fn, seconds=2.0):
    done = threading.Event()
    result = {}

    def target():
        try:
            result["value"] = fn()
        except Exception as e:           # raising is fine; hanging is not
            result["error"] = e
        done.set()

    threading.Thread(target=target, daemon=True).start()
    return done.wait(seconds), result


def test_apply_operations_with_unreachable_hash_does_not_hang(worker_for, base_rgb):
    tl = build_timeline([T, I, C])
    stale_hash = tl.current.history_hash
    remove(tl)                             # that hash no longer exists anywhere in the chain
    finished, _ = _runs_to_completion(lambda: worker_for(tl).applyOperations(base_rgb, stale_hash))
    assert finished, "applyOperations spun forever on a hash that is not in the timeline"


def test_apply_operations_after_removing_everything_restores_original(base_rgb):
    tl = build_timeline([T, I, C])
    for _ in range(3):
        remove(tl)
    finished, result = _runs_to_completion(lambda: render(tl, base_rgb))
    assert finished
    assert np.array_equal(result["value"], base_rgb)
