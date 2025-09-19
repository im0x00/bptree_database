import pytest
from node.node import LeafNode

def assert_strictly_ascending(xs):
    assert all(xs[i-1] < xs[i] for i in range(1, len(xs))), "keys not strictly ascending"

def test_leaf_insert_search_delete_basic():
    leaf = LeafNode()
    pairs = [(5, 50), (2, 20), (9, 90), (7, 70)]
    for k, v in pairs:
        leaf.insert(k, v)

    assert leaf.m == 4
    assert leaf.keys == [2, 5, 7, 9]
    assert leaf.vals == [20, 50, 70, 90]
    assert_strictly_ascending(leaf.keys)

    for k, v in pairs:
        found, i = leaf.search(k)
        assert found and leaf.vals[i] == v

    found, i = leaf.search(8)
    assert not found and i == 3  # insertion idx between 7 and 9

    assert leaf.delete(5) is True
    assert leaf.keys == [2, 7, 9]
    assert leaf.vals == [20, 70, 90]
    assert leaf.delete(5) is False

def test_leaf_split_returns_sep_and_preserves_order():
    leaf = LeafNode()
    for k in [1, 3, 5, 7, 9]:
        leaf.insert(k, k * 10)

    L, R, sep = leaf.split(cap=3)
    assert_strictly_ascending(L.keys)
    assert_strictly_ascending(R.keys)
    assert sep == R.keys[0]
    assert sorted(L.keys + R.keys) == [1, 3, 5, 7, 9]

def test_leaf_borrow_left_right_and_merge():
    left = LeafNode(); mid = LeafNode(); right = LeafNode()
    for k in [1, 3, 5]: left.insert(k, k*10)
    for k in [10]:      mid.insert(k, k*10)
    for k in [20,30,40]:right.insert(k, k*10)

    assert mid.borrow_left(left) is True
    assert_strictly_ascending(mid.keys)
    assert mid.keys[0] < 10

    mid2 = LeafNode(); right2 = LeafNode()
    for k in [10, 20]:    mid2.insert(k, k*10)
    for k in [30, 40, 50]: right2.insert(k, k*10)
    assert mid2.borrow_right(right2) is True
    assert_strictly_ascending(mid2.keys)
    assert mid2.keys[-1] < (right2.keys[0] if right2.keys else float('inf'))

    A = LeafNode(); B = LeafNode()
    for k in [1, 2]: A.insert(k, k)
    for k in [3, 4]: B.insert(k, k)
    A.right = 123; B.right = 456
    A.merge_with_right(B)
    assert A.keys == [1, 2, 3, 4]
    assert A.right == 456