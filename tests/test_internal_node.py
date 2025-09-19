import pytest
from node.node import InternalNode

def as_children(n: InternalNode):
    return n.lefts + [n.rightmost]

def assert_invariants(n: InternalNode):
    assert len(n.lefts) == len(n.keys)
    assert all(n.keys[i-1] < n.keys[i] for i in range(1, len(n.keys)))

def test_from_parts_and_route_rules():
    n = InternalNode.from_parts(keys=[10, 20, 30], lefts=[1, 2, 3], rightmost=4)
    assert_invariants(n)
    # Routing with bisect_right: <10 -> 1, [10,20) -> 2, [20,30) -> 3, >=30 -> 4
    assert n.route(0) == 1
    assert n.route(10) == 2
    assert n.route(15) == 2
    assert n.route(20) == 3
    assert n.route(29) == 3
    assert n.route(30) == 4
    assert n.route(999) == 4

def test_insert_child_begin_middle_end_replaces_old_child():
    # start with one key split between children: children = [100, 200]
    n = InternalNode.from_parts([20], [100], 200)

    # insert at beginning: replaces old child 100 with 10,11
    n.insert_child(sep=10, left_pid=10, right_pid=11)
    assert n.keys == [10, 20]
    assert as_children(n) == [10, 11, 200]
    assert 100 not in as_children(n)
    assert_invariants(n)

    # insert at end: replaces old child 200 with 30,31
    n.insert_child(sep=30, left_pid=30, right_pid=31)
    assert n.keys == [10, 20, 30]
    assert as_children(n) == [10, 11, 30, 31]
    assert 200 not in as_children(n)
    assert_invariants(n)

    # insert in the middle: replaces child covering [20,30) with 25,26
    n.insert_child(sep=25, left_pid=25, right_pid=26)
    assert n.keys == [10, 20, 25, 30]
    assert as_children(n) == [10, 11, 25, 26, 31]
    assert_invariants(n)

def test_split_separates_children_and_promotes_mid():
    # Build overfull internal; cap=3 so 4 keys triggers split
    n = InternalNode.from_parts([10, 20, 30, 40], [1, 2, 3, 4], 5)
    L, R, sep = n.split(cap=3)
    # Your mid policy is mid = len//2 -> sep == 30 for 4 keys
    assert sep in (20, 30)
    assert all(k < sep for k in L.keys)
    assert all(k > sep for k in R.keys)
    assert len(as_children(L)) == len(L.keys) + 1
    assert len(as_children(R)) == len(R.keys) + 1
    assert_invariants(L)
    assert_invariants(R)

def test_borrow_left_and_right_update_parent_separators():
    # Left borrow
    parent = InternalNode.from_parts([50], [100], 200)
    left   = InternalNode.from_parts([10, 20, 30], [1, 2, 3], 4)
    mid    = InternalNode.from_parts([60], [6], 7)
    ok = mid.borrow_left(left, parent, parent_idx=0, cap=5)
    assert ok
    assert parent.keys[0] == 30
    assert len(mid.keys) >= 2
    assert_invariants(left); assert_invariants(mid); assert_invariants(parent)

    # Right borrow
    parent = InternalNode.from_parts([50], [100], 200)
    mid    = InternalNode.from_parts([40], [4], 5)
    right  = InternalNode.from_parts([60, 70, 80], [6, 7, 8], 9)
    ok = mid.borrow_right(right, parent, parent_idx=0, cap=5)
    assert ok
    assert parent.keys[0] == 60         # parent gets right's old first key
    assert mid.keys[-1] == 50           # parent sep moved into mid
    assert_invariants(right); assert_invariants(mid); assert_invariants(parent)

def test_merge_with_right_pulls_sep_and_concatenates():
    left  = InternalNode.from_parts([10], [1], 2)
    right = InternalNode.from_parts([30, 40], [3, 4], 5)
    left.merge_with_right(sep_from_parent=20, right=right)
    assert left.keys == [10, 20, 30, 40]
    assert left.lefts == [1, 3, 4]
    assert left.rightmost == 5
    assert_invariants(left)