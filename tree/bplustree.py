# tree/bplustree.py
"""
- High-level tree operations (create, open, close)
- Tree traversal and path tracking
- Coordinate splits, merges, and rebalancing
- Maintain tree invariants and metadata
- Update header information
"""
from bisect import bisect_left
from errno import ECHILD
from fcntl import FASYNC
from os.path import islink
from readline import set_pre_input_hook

from node.node import InternalNode, LeafNode
from storage.index_header import IndexHeader, calc_page_size
from tree.error import InvalidArgumentError, CorruptionError, DuplicateKeyError
from storage.pager import Pager
from typing import Optional, Iterator
from node.serializer import Serializer

class BPlusTree:
    def __init__(self):
        self._pager: Pager = None
        self._hdr: IndexHeader = None
        self._ser = Serializer()

    def _load_leaf(self, pid: int):
        raw = self._pager.read_page(pid)
        return self._ser.decode_leaf(raw, self._pager.page_size)

    def _load_internal(self, pid: int):
        raw = self._pager.read_page(pid)
        return self._ser.decode_internal(raw, self._pager.page_size)

    def _write_leaf(self, pid: int, leaf):
        self._pager.write_page(pid, self._ser.encode_leaf(leaf, self._pager.page_size))

    def _write_internal(self, pid: int, node):
        self._pager.write_page(pid, self._ser.encode_internal(node, self._pager.page_size))

    def _siblings(self, parent, slot: int) -> tuple[Optional[int], Optional[int], Optional[int], Optional[int]]:
        """
        Return (left_pid, right_pid, left_sep_idx, right_sep_idx) for child at 'slot'.
        children: C0..Cm where m=len(keys). lefts[0..m-1], rightmost=Cm.
        Separator between Ci and Ci+1 is keys[i].
        """
        m = len(parent.keys)
        # left sibling
        left_pid = parent.lefts[slot - 1] if slot > 0 else None
        left_sep_idx = (slot - 1) if slot > 0 else None
        # right sibling
        if slot < m:
            right_pid = parent.lefts[slot + 1] if (slot + 1) < m else parent.rightmost
            right_sep_idx = slot
        else:
            right_pid = None
            right_sep_idx = None
        return left_pid, right_pid, left_sep_idx, right_sep_idx

    def _guard_open(self) -> None:
        if self._pager is None or self._hdr is None:
            raise InvalidArgumentError("Tree is not open/created")

    # ---lifecycle---
    def create(self, path: str, b: int) -> None:
        if getattr(self, "_pager", None):
            self._pager.close()
        self._pager = Pager(path= path, b=b, create= True)
        self._hdr = self._pager.read_header()

    def open(self, path: str) -> None:
        self._pager = Pager(path=path)
        self._hdr = self._pager.read_header()
        h = self._hdr
        if (h["height"] == 0) != (h["root_page_id"] == -1 and h["key_count"] == 0):
            raise CorruptionError("header inconsistent")
        if h["height"] == 0 and h.get("leftmost_leaf", -1) != -1:
            raise CorruptionError("leftmost_leaf must be -1 when empty")

    def search(self, k: int) -> tuple[Optional[int], list[list[int]]]:
        self._guard_open()
        assert self._hdr is not None and self._pager is not None
        path: list[list[int]] = []
        hdr = self._pager.read_header()

        # Empty tree case
        if hdr["root_page_id"] == -1:
            return None, path

        pid = hdr["root_page_id"]
        b = hdr["b"]
        page_size = calc_page_size(b)

        while True:
            raw = self._pager.read_page(pid)
            ntype = self._ser.peek_type(raw)

            if ntype == self._ser.LEAF:
                leaf = self._ser.decode_leaf(raw, page_size)
                found, idx = leaf.search(k)
                # Return the result - either (value, path) or (None, path)
                return (leaf.vals[idx], path) if found else (None, path)

            elif ntype == self._ser.INTERNAL:
                internal = self._ser.decode_internal(raw, page_size)
                path.append(internal.keys.copy())
                pid = internal.route(k)

            else:
                raise CorruptionError("Unexpected node type")

    def range(self, lo: int, hi: int) -> Iterator[tuple[int, int]]:
        """
        Range search from lo to hi (inclusive).

        Yields:
            Tuples of (key, value) for all keys in range [lo, hi]
        """
        self._guard_open()

        # Empty range case
        if lo > hi:
            return  # Just return without yielding anything

        # Find starting position
        start_pid, start_idx = self._find_leaf_pid_and_index(lo)
        if start_pid == -1:
            return  # Empty tree

        pid = start_pid
        idx = start_idx

        # Traverse leaves from left to right
        while pid != -1:
            raw = self._pager.read_page(pid)
            leaf = self._ser.decode_leaf(raw, self._pager.page_size)

            # Adjust starting index
            if idx < 0:
                idx = 0
            if idx > len(leaf.keys):
                idx = len(leaf.keys)

            # Yield keys in current leaf that are in range
            for j in range(idx, len(leaf.keys)):
                k = leaf.keys[j]
                if k > hi:
                    return  # Exceeded upper bound
                if lo <= k <= hi:  # Only yield if actually in range
                    yield (k, leaf.vals[j])

            # Move to next leaf
            pid = leaf.right
            idx = 0  # Start from beginning of next leaf

    def _find_leaf_pid_and_index(self, k: int) -> tuple[int, int]:
        hdr = self._pager.read_header()
        root = hdr["root_page_id"]
        if root == -1:
            return -1, -1

        pid = root
        page_size = self._pager.page_size

        while True:
            raw = self._pager.read_page(pid)
            ntype = self._ser.peek_type(raw)
            if ntype == self._ser.INTERNAL:
                internal = self._ser.decode_internal(raw, page_size)
                pid = internal.route(k)
                continue
            elif ntype == self._ser.LEAF:
                leaf = self._ser.decode_leaf(raw, page_size)
                found, idx = leaf.search(k)
                return pid, idx
            else:
                raise CorruptionError("Unexpected node type while finding leaf")

    from dataclasses import dataclass
    from typing import Optional

    @dataclass
    class ParentFrame:
        pid: int  # page id of the parent node
        slot: int  # which child pointer (or key slot) we followed to descend

    def _get_node_by_pid(self, pid):
        raw = self._pager.read_page(pid)
        ntype = self._ser.peek_type(raw)
        page_size = self._pager.page_size
        if ntype == self._ser.LEAF:
            return self._ser.decode_leaf(raw, page_size)
        elif ntype == self._ser.INTERNAL:
            return self._ser.decode_internal(raw, page_size)

    def _min_key_of_subtree(self, pid: int) -> int:
        """Return minimum key in subtree rooted at pid (walk leftmost)."""
        ps = self._pager.page_size
        while True:
            raw = self._pager.read_page(pid)
            typ = self._ser.peek_type(raw)
            if typ == self._ser.LEAF:
                leaf = self._ser.decode_leaf(raw, ps)
                # [가정] leaf.keys non-empty when called appropriately
                return leaf.keys[0]
            elif typ == self._ser.INTERNAL:
                node = self._ser.decode_internal(raw, ps)
                # go to leftmost child of this internal
                pid = node.lefts[0] if node.m > 0 else node.rightmost
            else:
                raise CorruptionError("unexpected node type in _min_key_of_subtree")

    def _recompute_separators(self, pid: int) -> None:
        node = self._load_internal(pid)
        kids = node.lefts + [node.rightmost]
        for i in range(len(node.keys)):
            node.keys[i] = self._min_key_of_subtree(kids[i + 1])
        self._write_internal(pid, node)

    def _maybe_fix_parent_sep_for_child(self, parent_pid: int, slot: int) -> None:
        parent = self._load_internal(parent_pid)
        kids = parent.lefts + [parent.rightmost]
        if 0 <= slot < len(parent.keys):
            parent.keys[slot] = self._min_key_of_subtree(kids[slot + 1])
            self._write_internal(parent_pid, parent)

    def insert(self, k: int, v: int) -> None:
        self._guard_open()
        hdr = self._pager.read_header()
        ps = self._pager.page_size

        if hdr["root_page_id"] == -1:
            pid = self._pager.alloc_page()
            leaf = LeafNode.from_parts([], [], -1)
            leaf.insert(k, v)
            self._pager.write_page(pid, self._ser.encode_leaf(leaf, ps))
            hdr["root_page_id"] = pid
            hdr["height"] = 1
            hdr["node_count"] += 1
            hdr["leftmost_leaf"] = pid
            hdr["key_count"] += 1
            self._hdr = hdr
            self._pager.write_header(hdr)
            return

        pid = hdr["root_page_id"]
        pf: list[BPlusTree.ParentFrame] = []
        while True:
            raw = self._pager.read_page(pid)
            ntype = self._ser.peek_type(raw)

            if ntype == self._ser.INTERNAL:
                parent = self._ser.decode_internal(raw, ps)
                i = bisect_left(parent.keys, k)
                pf.append(BPlusTree.ParentFrame(pid=pid, slot=i))
                next_pid = parent.lefts[i] if i < len(parent.keys) else parent.rightmost
                if next_pid == pid:
                    raise RuntimeError(f"cycle in descent: parent pid={pid}, i={i}")
                pid = next_pid
            else: #leaf
                leaf: LeafNode = self._ser.decode_leaf(raw, ps)
                found, _idx = leaf.search(k)
                if found:
                    raise DuplicateKeyError("No duplicated key is allowed")
                leaf.insert(k, v)
                hdr["key_count"] += 1

                if len(leaf.keys) <= self._ser.get_capacity_leaf(ps):
                    self._write_leaf(pid, leaf)

                    if _idx == 0 and pf:
                        top = pf[-1]
                        self._maybe_fix_parent_sep_for_child(top.pid, top.slot)
                    self._hdr = hdr
                    self._pager.write_header(hdr)
                    return

                L, R, _ = leaf.split(self._ser.get_capacity_leaf(ps))
                r_pid = self._pager.alloc_page()
                R.right = leaf.right
                L.right = r_pid

                self._pager.write_page(pid, self._ser.encode_leaf(L, ps))
                self._pager.write_page(r_pid, self._ser.encode_leaf(R, ps))
                hdr["node_count"] += 1
                sep = self._min_key_of_subtree(r_pid)

                while True:
                    if not pf:
                        new_root_pid = self._pager.alloc_page()
                        new_root = InternalNode.from_parts([sep], [pid], r_pid)
                        self._pager.write_page(new_root_pid, self._ser.encode_internal(new_root, ps))
                        hdr["root_page_id"] = new_root_pid
                        hdr["height"] += 1
                        hdr["node_count"] += 1
                        self._hdr = hdr
                        self._pager.write_header(hdr)
                        return
                    p = pf.pop()
                    parent_raw = self._pager.read_page(p.pid)
                    parent_node = self._ser.decode_internal(parent_raw, ps)
                    parent_node.insert_child_at(p.slot, sep, pid, r_pid)

                    if len(parent_node.keys) <= self._ser.get_capacity_internal(ps):
                        self._write_internal(p.pid, parent_node)
                        self._recompute_separators(p.pid)
                        self._pager.write_header(hdr)
                        self._hdr = hdr
                        return

                    Lp, Rp, _ = parent_node.split(self._ser.get_capacity_internal(ps))
                    rp_pid = self._pager.alloc_page()

                    self._pager.write_page(p.pid, self._ser.encode_internal(Lp, ps))
                    self._pager.write_page(rp_pid, self._ser.encode_internal(Rp, ps))
                    hdr["node_count"] += 1

                    self._recompute_separators(p.pid)
                    self._recompute_separators(rp_pid)

                    sep = self._min_key_of_subtree(rp_pid)

                    pid, r_pid = p.pid, rp_pid


    def delete(self, k: int) -> bool:
        self._guard_open()
        assert self._hdr is not None and self._pager is not None
        hdr = self._pager.index_hdr

        b = hdr.b
        page_size = calc_page_size(b)
        pid = hdr.root_page_id
        parent_stack: list[BPlusTree.ParentFrame] = []

        while True:
            raw = self._pager.read_page(pid)
            ntype = self._ser.peek_type(raw)

            if ntype == self._ser.INTERNAL:
                internal = self._ser.decode_internal(raw, page_size)
                idx = bisect_left(internal.keys, k)
                parent_stack.append(BPlusTree.ParentFrame(pid=pid, slot= idx))
                pid = internal.route(k)
            else:
                leaf = self._ser.decode_leaf(raw, page_size)
                break

        found, idx = leaf.search(k)
        if not found:
            return False

        leaf.delete(k)
        self._write_leaf(pid, leaf)
        hdr.key_count -= 1

        # root is a leaf
        if pid == hdr.root_page_id:
            if len(leaf.keys) == 0:
                self._pager.free_page(pid)
                hdr.root_page_id = -1
                hdr.height = 0
                hdr.leftmost_leaf = -1
                hdr.node_count -= 1
            self._pager.write_header(hdr)
            self._hdr = hdr
            return True

        capL = self._ser.get_capacity_leaf(page_size)
        minL = max(1, (capL + 1) // 2)  # ceil(cap/2)

        # no underflow at leaf
        if len(leaf.keys) >= minL:
            if parent_stack:
                pf = parent_stack[-1]
                self._recompute_separators(pf.pid)
            self._pager.write_header(hdr)
            self._hdr = hdr
            return True

        cur_pid = pid
        cur_is_leaf = True

        while True:

            if cur_is_leaf:
                if not parent_stack:
                    self._pager.write_header(hdr); self._hdr = hdr
                    return True
                pf = parent_stack.pop()
                parent = self._load_internal(pf.pid)
                left_pid, right_pid, left_sep_idx, right_sep_idx = self._siblings(parent, pf.slot)

                if left_pid is not None:
                    L = self._load_leaf(left_pid)
                    if len(L.keys) > minL:
                        leaf.borrow_left(L)
                        self._write_leaf(left_pid, L)
                        self._write_leaf(cur_pid, leaf)
                        self._recompute_separators(pf.pid)
                        self._pager.write_header(hdr);
                        self._hdr = hdr
                        return True
                if right_pid is not None:
                    R = self._load_leaf(right_pid)
                    if R.m > minL:
                        leaf.borrow_right(R)
                        self._write_leaf(right_pid, R)
                        self._write_leaf(cur_pid, leaf)
                        self._recompute_separators(pf.pid)
                        self._pager.write_header(hdr);
                        self._hdr = hdr
                        return True

                if right_pid is not None:
                    R = self._load_leaf(right_pid)
                    leaf.merge_with_right(R)
                    self._write_leaf(cur_pid, leaf)
                    self._pager.free_page(right_pid);
                    hdr.node_count -= 1
                    parent.delete_child_at(right_sep_idx)
                    self._write_internal(pf.pid, parent)
                    self._recompute_separators(pf.pid)
                    cur_is_leaf = False
                    cur_pid = pf.pid
                    continue

                elif left_pid is not None:
                    L = self._load_leaf(left_pid)
                    L.merge_with_right(leaf)
                    self._write_leaf(left_pid, L)
                    # leftmost 갱신
                    if hdr.leftmost_leaf == cur_pid:
                        hdr.leftmost_leaf = left_pid
                    self._pager.free_page(cur_pid);
                    hdr.node_count -= 1
                    parent.delete_child_at(left_sep_idx)
                    self._write_internal(pf.pid, parent)
                    self._recompute_separators(pf.pid)
                    cur_is_leaf = False
                    cur_pid = pf.pid
                    continue

                self._pager.write_header(hdr);
                self._hdr = hdr
                return True

            else: #underflow in internal
                node = self._load_internal(cur_pid)
                capI = self._ser.get_capacity_internal(page_size)
                minI = max(1, (capI + 1) // 2)

                if node.m >= minI:
                    self._pager.write_header(hdr);
                    self._hdr = hdr
                    return True

                if not parent_stack:
                    if node.m == 0:
                        new_root = node.rightmost
                        self._pager.free_page(cur_pid)
                        hdr.root_page_id = new_root
                        hdr.height -= 1
                        hdr.node_count -= 1
                    self._pager.write_header(hdr)
                    self._hdr = hdr
                    return True

                up = parent_stack.pop()
                grand = self._load_internal(up.pid)
                lpid, rpid, lidx, ridx = self._siblings(grand, up.slot)

                if lpid is not None:
                    L = self._load_internal(lpid)
                    if L.m > minI:
                        node.borrow_left(L, grand, lidx, capI)
                        self._write_internal(lpid, L)
                        self._write_internal(cur_pid, node)
                        self._write_internal(up.pid, grand)
                        self._recompute_separators(up.pid)
                        self._pager.write_header(hdr);
                        self._hdr = hdr
                        return True

                if rpid is not None:
                    R = self._load_internal(rpid)
                    if R.m > minI:
                        node.borrow_right(R, grand, up.slot, capI)
                        self._write_internal(rpid, R)
                        self._write_internal(cur_pid, node)
                        self._write_internal(up.pid, grand)
                        self._recompute_separators(up.pid)
                        self._pager.write_header(hdr);
                        self._hdr = hdr
                        return True

                if rpid is not None:
                    sep = grand.keys[ridx]
                    R = self._load_internal(rpid)
                    node.merge_with_right(sep, R)
                    self._write_internal(cur_pid, node)
                    self._pager.free_page(rpid)
                    hdr.node_count -= 1
                    grand.delete_child_at(ridx)
                    self._write_internal(up.pid, grand)
                    self._recompute_separators(up.pid)
                    cur_pid = up.pid
                elif lpid is not None:
                    sep = grand.keys[lidx]
                    L = self._load_internal(lpid)
                    L.merge_with_right(sep, node)
                    self._write_internal(lpid, L)
                    self._pager.free_page(cur_pid)
                    hdr.node_count -= 1
                    grand.delete_child_at(lidx)
                    self._write_internal(up.pid, grand)
                    self._recompute_separators(up.pid)
                    cur_pid = up.pid
                else:
                    self._pager.write_header(hdr);
                    self._hdr = hdr
                    return True

    def close(self):
        if self._pager is not None:
            # Write header if it exists and tree was modified
            # (though operations should have already written it)
            if self._hdr is not None:
                try:
                    self._pager.write_header(self._hdr)
                except Exception:
                    # If write fails during close, still try to close pager
                    pass

            # Close the pager - this should flush any buffered pages and close the file
            try:
                self._pager.close()
            except Exception:
                # Ensure we still reset state even if close fails
                pass

            # Reset internal state
        self._pager = None
        self._hdr = None



