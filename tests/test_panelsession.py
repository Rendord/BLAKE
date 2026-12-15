"""OperationTimeline / TimeLineNode: structure, hashing, strength, cursor movement."""
import pytest
from conftest import (
    build_timeline,
    cursor_position,
    insert,
    op_names,
    remove,
    strengths,
)

from viewer import panelsession

T, I = ("Threshold",), ("Invert",)
O, C = ("Morph Open",), ("Morph Close",)


def hashes(tl):
    out, n = [], tl.tail
    while n is not None:
        out.append(n.history_hash)
        n = n.next
    return out


def assert_links_consistent(tl):
    n = tl.tail
    assert n.previous is None and n.is_root
    count = 0
    while n.next is not None:
        assert n.next.previous is n
        n = n.next
        count += 1
    assert count == tl.timeline_size


# ------------------------------------------------------------------ root
def test_root_node():
    root = panelsession.RootNode()
    assert root.is_root
    assert root.label == "Root"
    assert root.strength == 0
    assert root.previous is None and root.next is None


def test_new_timeline_is_just_root():
    tl = panelsession.OperationTimeline()
    assert tl.current is tl.tail and tl.current.is_root
    assert tl.timeline_size == 0


# --------------------------------------------------------------- hashing
def test_same_ops_same_hashes():
    assert hashes(build_timeline([T, O, C])) == hashes(build_timeline([T, O, C]))


def test_order_matters_for_hash():
    assert build_timeline([T, I]).current.history_hash != build_timeline([I, T]).current.history_hash


def test_params_matter_for_hash():
    a = build_timeline([("Morph Open", {"kernel_size": 3})])
    b = build_timeline([("Morph Open", {"kernel_size": 5})])
    assert a.current.history_hash != b.current.history_hash


def test_all_hashes_in_a_timeline_are_distinct():
    h = hashes(build_timeline([I, I, I, I]))
    assert len(set(h)) == len(h)


# -------------------------------------------------------------- strength
@pytest.mark.parametrize("ops, expected", [
    ([T], [1]),
    ([T, T, T], [1, 2, 3]),
    ([T, I, T], [1, 1, 1]),
    ([C, C, I, C, C, C], [1, 2, 1, 1, 2, 3]),
    ([O, C], [1, 1]),                      # different morph types do not stack
])
def test_strength_is_run_length_when_appending(ops, expected):
    assert strengths(build_timeline(ops)) == expected


def test_find_start_of_stack_points_at_node_before_the_run():
    tl = build_timeline([I, T, T, T])
    last = tl.current
    assert last.findStartOfStack() == tl.tail.next.history_hash   # the Invert before the stack


def test_find_start_of_stack_for_first_stack_is_root():
    tl = build_timeline([T, T])
    assert tl.current.findStartOfStack() == tl.tail.history_hash


# ---------------------------------------------------------------- insert
def test_insert_at_end():
    tl = build_timeline([T, O])
    assert op_names(tl) == ["Threshold", "Morph Open"]
    assert tl.timeline_size == 2
    assert tl.current.op.label == "Morph Open"
    assert_links_consistent(tl)


def test_insert_in_middle_relinks_and_rehashes_downstream():
    tl = build_timeline([T, C])
    tl.descend()                      # cursor on Threshold
    insert(tl, I)                     # Threshold, Invert, Close
    assert op_names(tl) == ["Threshold", "Invert", "Morph Close"]
    assert_links_consistent(tl)
    assert hashes(tl) == hashes(build_timeline([T, I, C]))


def test_insert_at_beginning():
    tl = build_timeline([T])
    tl.descend()                      # root
    insert(tl, I)
    assert op_names(tl) == ["Invert", "Threshold"]
    assert hashes(tl) == hashes(build_timeline([I, T]))
    assert tl.current.op.label == "Invert"


# ---------------------------------------------------------------- remove
def test_remove_last_moves_cursor_back():
    tl = build_timeline([T, I])
    remove(tl)
    assert op_names(tl) == ["Threshold"]
    assert tl.current.op.label == "Threshold"
    assert tl.timeline_size == 1
    assert_links_consistent(tl)


def test_remove_middle_moves_cursor_forward_and_rehashes():
    tl = build_timeline([T, I, C])
    tl.descend()                      # on Invert
    remove(tl)
    assert op_names(tl) == ["Threshold", "Morph Close"]
    assert tl.current.op.label == "Morph Close"
    assert hashes(tl) == hashes(build_timeline([T, C]))
    assert_links_consistent(tl)


def test_remove_at_root_is_noop():
    tl = build_timeline([T])
    tl.descend()
    remove(tl)
    assert tl.timeline_size == 1 and tl.current.is_root


def test_removed_node_is_detached():
    tl = build_timeline([T, I])
    gone = tl.current
    remove(tl)
    assert gone.next is None and gone.previous is None


def test_remove_everything_returns_to_empty_root_state():
    tl = build_timeline([T, I, C])
    for _ in range(3):
        remove(tl)
    assert tl.current is tl.tail and tl.current.is_root
    assert tl.timeline_size == 0
    assert tl.tail.next is None


# ------------------------------------------------------------- navigation
def test_ascend_descend_bounds():
    tl = build_timeline([T, I])
    tl.ascend()                        # already at end: no-op
    assert cursor_position(tl) == 2
    tl.descend(); tl.descend(); tl.descend()
    assert cursor_position(tl) == 0 and tl.current.is_root
