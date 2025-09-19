# tests/test_bplustree_delete.py
import os
import random
import math
import pytest

from tree.bplustree import BPlusTree
from node.node import LeafNode, InternalNode

# ---------- helpers ----------
def open_new(db_path, b=8):
    t = BPlusTree()
    t.create(db_path, b)
    return t

def reopen(tree, db_path):
    tree._pager.close()
    t = BPlusTree()
    t.open(db_path)
    return t

def exists(tree: BPlusTree, k: int) -> bool:
    pid, idx = tree._find_leaf_pid_and_index(k)
    if pid == -1:
        return False
    leaf = tree._ser.decode_leaf(tree._pager.read_page(pid), tree._pager.page_size)
    found, _ = leaf.search(k)
    return found

def all_pairs_from_range_api(tree: BPlusTree):
    out = []
    hdr = tree._pager.read_header()
    if hdr["root_page_id"] == -1:
        return out
    # walk from leftmost leaf
    pid = hdr["leftmost_leaf"]
    while pid != -1:
        page = tree._pager.read_page(pid)
        if tree._ser.peek_type(page) != tree._ser.LEAF:
            raise AssertionError("leftmost_leaf does not point to a leaf")
        leaf = tree._ser.decode_leaf(page, tree._pager.page_size)
        out.extend(zip(leaf.keys, leaf.vals))
        pid = leaf.right
    return out

def iter_all_used_pids(tree: BPlusTree):
    ps = tree._pager.page_size
    sz = os.fstat(tree._pager.fd.fileno()).st_size
    total = sz // ps
    for pid in range(1, total):  # skip header page 0
        page = tree._pager.read_page(pid)
        t = tree._ser.peek_type(page)
        if t == tree._ser.FREE:
            continue
        yield pid, t, page

def min_key_in_subtree(tree: BPlusTree, pid: int):
    ps = tree._pager.page_size
    while True:
        page = tree._pager.read_page(pid)
        typ = tree._ser.peek_type(page)
        if typ == tree._ser.LEAF:
            leaf = tree._ser.decode_leaf(page, ps)
            return None if len(leaf.keys) == 0 else leaf.keys[0]
        elif typ == tree._ser.INTERNAL:
            node = tree._ser.decode_internal(page, ps)
            # children = lefts + [rightmost]
            if node.m == 0:
                pid = node.rightmost
            else:
                pid = node.lefts[0]
        else:
            raise AssertionError("unexpected FREE inside subtree")

def children_of_internal(node: InternalNode):
    return node.lefts + [node.rightmost]

def assert_tree_ok(tree: BPlusTree):
    s = tree._ser
    ps = tree._pager.page_size
    hdr = tree._pager.read_header()

    def leftmost_leaf_info(pid: int):
        """우측 서브트리의 최소 리프 pid와 그 키 일부를 반환."""
        while True:
            page = tree._pager.read_page(pid)
            t = s.peek_type(page)
            if t == s.LEAF:
                leaf = s.decode_leaf(page, ps)
                return pid, leaf.keys[:8]
            node = s.decode_internal(page, ps)
            pid = node.lefts[0] if node.m > 0 else node.rightmost

    # header/root invariants
    if hdr["root_page_id"] == -1:
        assert hdr["height"] == 0, f"empty but height={hdr['height']}"
        assert hdr["key_count"] == 0, f"empty but key_count={hdr['key_count']}"
        assert hdr["leftmost_leaf"] == -1, f"empty but leftmost_leaf={hdr['leftmost_leaf']}"
        return

    # linear scan via leftmost leaf
    pairs = all_pairs_from_range_api(tree)
    keys = [k for k, _ in pairs]
    if keys != sorted(keys):
        raise AssertionError(f"keys not sorted: first_bad={next(i for i in range(1,len(keys)) if keys[i-1]>keys[i])},")
    if len(keys) != hdr["key_count"]:
        raise AssertionError(f"key_count mismatch: leaves={len(keys)} header={hdr['key_count']} hdr={hdr}")

    # walk all nodes and check occupancy and structure
    capL = s.get_capacity_leaf(ps)
    minL = max(1, math.ceil(capL / 2))
    capI = s.get_capacity_internal(ps)
    minI = max(1, math.ceil(capI / 2))

    leaf_pages = 0
    internal_pages = 0

    for pid, typ, page in iter_all_used_pids(tree):
        if typ == s.LEAF:
            leaf_pages += 1
            leaf = s.decode_leaf(page, ps)
            if pid != hdr["root_page_id"]:
                if not ((len(leaf.keys) >= minL) or (hdr["height"] == 1)):
                    raise AssertionError(f"leaf underflow pid={pid} m={len(leaf.keys)} min={minL}")
        elif typ == s.INTERNAL:
            internal_pages += 1
            node = s.decode_internal(page, ps)
            m = node.m
            if pid != hdr["root_page_id"]:
                if not ((m >= minI) or (hdr["height"] == 1)):
                    raise AssertionError(f"internal underflow pid={pid} m={m} min={minI}")
            kids = children_of_internal(node)
            if len(kids) != m + 1:
                raise AssertionError(f"child count mismatch pid={pid} keys={m} kids={len(kids)}")
            for child_pid in kids:
                ct = s.peek_type(tree._pager.read_page(child_pid))
                if ct not in (s.LEAF, s.INTERNAL):
                    raise AssertionError(f"bad child type pid={pid} child={child_pid} type={ct}")
            # separator correctness with rich context
            for i in range(m):
                right_min = min_key_in_subtree(tree, kids[i + 1])
                if right_min is None:
                    raise AssertionError(f"empty right subtree pid={pid} i={i} kids={kids}")
                if node.keys[i] != right_min:
                    leaf_pid, leaf_head = leftmost_leaf_info(kids[i + 1])
                    left_child = kids[i]
                    right_child = kids[i + 1]
                    raise AssertionError(
                        "separator mismatch: "
                        f"pid={pid} i={i} key={node.keys[i]} expected={right_min} "
                        f"left_child={left_child} right_child={right_child} "
                        f"right_leaf_pid={leaf_pid} right_leaf_head={leaf_head} "
                        f"node_keys={node.keys} kids={kids}"
                    )
        else:
            raise AssertionError(f"unexpected FREE pid={pid}")

    computed_nodes = leaf_pages + internal_pages
    if not (computed_nodes <= hdr["node_count"] or hdr["node_count"] == 0):
        raise AssertionError(f"node_count lower-bound failed: computed={computed_nodes} header={hdr['node_count']}")

# ---------- tests ----------
@pytest.mark.parametrize("b", [6, 24])
def test_delete_from_single_leaf(tmp_path, b):
    db = tmp_path / "t.idx"
    t = open_new(str(db), b=b)
    # force single leaf only
    for k in [1, 3, 5, 7, 9]:
        t.insert(k, k * 10)
    assert_tree_ok(t)

    # delete middle, ends, and missing
    assert t.delete(5) is True
    assert t.delete(2) is False
    assert t.delete(1) is True
    assert exists(t, 5) is False
    assert exists(t, 1) is False
    assert_tree_ok(t)

    # delete remaining to empty and root cleanup
    for k in [3, 7, 9]:
        assert t.delete(k) is True
    assert_tree_ok(t)

@pytest.mark.parametrize("b", [6, 24])
def test_delete_borrow_and_merge(tmp_path, b):
    db = tmp_path / "t2.idx"
    t = open_new(str(db), b=b)

    # Build enough keys to get multiple leaves under a 1-level internal root
    ps = t._pager.page_size
    capL = t._ser.get_capacity_leaf(ps)
    n = capL * 3 + 30  # >= 3 full leaves
    for k in range(n):
        t.insert(k, k + 1000)
    assert_tree_ok(t)

    # Delete a dense middle interval to trigger borrows and merges
    mid_lo = capL + 5
    mid_hi = capL * 2 - 5
    for k in range(mid_lo, mid_hi + 1):
        assert t.delete(k) is True
        # spot-check invariants on the way
        if k % 50 == 0:
            assert_tree_ok(t)

    # After mass delete, run full integrity
    assert_tree_ok(t)

    # Verify range correctness matches ground truth
    pairs = all_pairs_from_range_api(t)
    remaining = set(range(n)) - set(range(mid_lo, mid_hi + 1))
    assert [k for k, _ in pairs] == sorted(remaining)

@pytest.mark.parametrize("b", [6, 24])
def test_delete_root_shrink_to_leaf_then_empty(tmp_path, b):
    db = tmp_path / "t3.idx"
    t = open_new(str(db), b=b)

    ps = t._pager.page_size
    capL = t._ser.get_capacity_leaf(ps)

    # Enough keys for an internal root
    n = capL + 20
    for k in range(n):
        t.insert(k, -k)
    assert_tree_ok(t)

    # Delete until structure collapses to single leaf
    for k in range(0, n, 2):  # remove half
        assert t.delete(k) is True
    assert_tree_ok(t)

    # Delete the rest to empty tree
    for k in range(1, n, 2):
        assert t.delete(k) is True
    assert_tree_ok(t)

@pytest.mark.parametrize("b", [6, 24])
def test_delete_random_sequences(tmp_path, b):
    db = tmp_path / "t4.idx"
    t = open_new(str(db), b=b)

    # Build
    N = 800  # ensures multi-leaf
    keys = list(range(N))
    random.seed(42)
    random.shuffle(keys)
    for k in keys:
        t.insert(k, k)
    assert_tree_ok(t)

    # Random delete half
    dels = keys[: N // 2]
    for k in dels:
        assert t.delete(k) is True
        if k % 97 == 0:
            assert_tree_ok(t)

    # Remaining should still be findable and ordered
    for k in keys[N // 2 :]:
        assert exists(t, k) is True
    assert_tree_ok(t)

    # Delete rest
    for k in keys[N // 2 :]:
        assert t.delete(k) is True
    assert_tree_ok(t)

def test_delete_idempotent_missing_key(tmp_path):
    db = tmp_path / "t5.idx"
    t = open_new(str(db), b=8)
    for k in [10, 20, 30]:
        t.insert(k, 1)
    assert t.delete(40) is False
    assert t.delete(40) is False
    assert_tree_ok(t)