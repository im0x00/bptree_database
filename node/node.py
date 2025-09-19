# tree/node.py

from __future__ import annotations
from storage.pager import Pager
import math, bisect

class LeafNode:
    def __init__(self):
        self.keys: list[int] = []
        self.vals: list[int] = []
        self.right: int = -1

    @property
    def m(self) -> int:
        return len(self.keys)

    @classmethod
    def from_parts(cls, keys: list[int], vals: list[int], right: int = -1) -> "LeafNode":
        if len(vals) != len(keys):
            raise ValueError("vals length must equal keys length")
        if any(keys[i - 1] >= keys[i] for i in range(1, len(keys))):
            raise ValueError("keys must be strictly ascending")
        n = cls()
        n.keys = list(keys)
        n.vals = list(vals)
        n.right = int(right)
        return n

    def search(self, k: int) -> tuple[bool, int]:
        i = bisect.bisect_left(self.keys, k)
        if i < len(self.keys) and self.keys[i] == k:
            return True, i
        return False, i

    def insert(self, k: int, v: int) -> None:
        found, i = self.search(k)
        if found:
            raise ValueError("duplicate key")
        self.keys.insert(i, k)
        self.vals.insert(i, v)

    def split(self, cap: int) -> tuple["LeafNode", "LeafNode", int]:
        m = len(self.keys)
        assert m > cap
        t = (m + 1) // 2
        L = LeafNode()
        R = LeafNode()
        L.keys, L.vals = self.keys[:t], self.vals[:t]
        R.keys, R.vals = self.keys[t:], self.vals[t:]
        # sibling 포인터는 트리 쪽에서 pid 할당 후 L.right=R_pid, R.right=self.right 로 최종 세팅
        sep = R.keys[0]
        return L, R, sep

    def delete(self, k: int) -> bool:
        found, i = self.search(k)
        if not found:
            return False
        self.keys.pop(i)
        self.vals.pop(i)
        return True

    def borrow_left(self, left: "LeafNode"):
        if not left.keys:
            return False
        k = left.keys.pop()
        v = left.vals.pop()
        i = 0
        self.keys.insert(i, k)
        self.vals.insert(i, v)
        return True

    def borrow_right(self, right: "LeafNode"):
        if not right.keys:
            return False
        k = right.keys.pop(0)
        v = right.vals.pop(0)
        i = bisect.bisect_left(self.keys, k)
        self.keys.insert(i, k)
        self.vals.insert(i, v)
        return True

    def merge_with_right(self, R: "LeafNode"):
        self.keys.extend(R.keys)
        self.vals.extend(R.vals)
        self.right = R.right
        # _key_sanity 대신 assert 오름차순 한 줄
        assert all(self.keys[i - 1] < self.keys[i] for i in range(1, len(self.keys)))

class InternalNode:

    def __init__(self):
        self.keys: list[int] = []
        self.lefts: list[int] = []
        self.rightmost: int = -1

    @property
    def m(self) -> int:
        return len(self.keys)

    @classmethod
    def from_parts(cls, keys: list[int], lefts: list[int], rightmost: int) -> "InternalNode":
        """
        Construct node from components. Validates simple invariants.
        lefts must have length == len(keys)
        """
        if len(lefts) != len(keys):
            raise ValueError("lefts length must equal keys length")
        node = cls()
        node.keys = list(keys)
        node.lefts = list(lefts)
        node.rightmost = int(rightmost)
        # optional sanity check: strict ascending keys
        if any(node.keys[i - 1] >= node.keys[i] for i in range(1, len(node.keys))):
            raise ValueError("keys must be strictly ascending")
        return node

    def route(self, k: int) -> int:
        i = bisect.bisect_right(self.keys, k)
        return self.lefts[i] if i < len(self.keys) else self.rightmost

    def insert_child(self, sep: int, left_pid: int, right_pid: int) -> None:
        i = bisect.bisect_left(self.keys, sep)
        if i < len(self.keys) and self.keys[i] == sep:
            raise ValueError("duplicate separator")
        self.keys.insert(i, sep)
        # rebuild children, insert two children, then fold back into lefts + rightmost
        children = self.lefts + [self.rightmost]

        children[i] = left_pid
        children.insert(i + 1, right_pid)  # new right child at i+1
        self.lefts = children[:-1]
        self.rightmost = children[-1]

    def insert_child_at(self, slot: int, sep: int, left_pid: int, right_pid: int) -> None:
        # keys에 sep을 slot 위치에 삽입
        self.keys.insert(slot, sep)

        # 기존 자식 배열 재구성 후, slot 자리를 left_pid로 대체하고
        # 그 오른쪽에 right_pid 삽입
        children = self.lefts + [self.rightmost]  # 길이 = m+1
        children[slot] = left_pid
        children.insert(slot + 1, right_pid)

        # 다시 lefts/rightmost로 분해
        self.lefts = children[:-1]
        self.rightmost = children[-1]

    def split(self, cap: int) -> (InternalNode, InternalNode, int):
        if len(self.keys) <= cap: #cap = max_keys
            return None
        mid = len(self.keys) // 2
        sep = self.keys[mid]
        L: InternalNode = InternalNode(); R: InternalNode = InternalNode()

        # children: C0..Cm where C0..C_{m-1}=lefts and C_m=rightmost
        children = self.lefts + [self.rightmost]

        # left gets children C0..C_mid
        L.keys = self.keys[:mid]
        L.lefts = children[:mid]
        L.rightmost = children[mid]

        # right gets children C_{mid+1}..C_m
        R.keys = self.keys[mid + 1:]
        R.lefts = children[mid + 1: -1]
        R.rightmost = children[-1]
        return L, R, sep  # TODO: I must update parent pointers for all L/R children in upper layer

    def delete_child_at(self, idx: int) -> None:
        children = self.lefts + [self.rightmost]  # len = len(keys) + 1
        children.pop(idx + 1)
        self.keys.pop(idx)
        self.lefts = children[:-1]
        self.rightmost = children[-1]

    def borrow_left(self, left: InternalNode, parent: InternalNode, parent_idx:int, cap: int):
        if left.m <= max(1, (cap + 1) // 2):
            return False
        sep = parent.keys[parent_idx]
        # move left's last key up, bring sep down
        promoted = left.keys.pop()
        moved_child = left.rightmost
        # left.rightmost becomes its last left child
        left.rightmost = left.lefts.pop() if left.lefts else -1

        # self takes sep as new first key and moved_child as new first left
        self.keys.insert(0, sep)
        self.lefts.insert(0, moved_child)

        # parent separator becomes promoted key
        parent.keys[parent_idx] = promoted
        return True

    def borrow_right(self, right: "InternalNode", parent: "InternalNode", parent_idx: int, cap: int):
        if right.m <= max(1, (cap + 1) // 2):
            return False
        sep = parent.keys[parent_idx]
        # self takes sep as new last key; its rightmost becomes a left child
        self.keys.append(sep)
        self.lefts.append(self.rightmost)
        # parent separator becomes right's first key; self.rightmost becomes right's first child
        parent.keys[parent_idx] = right.keys.pop(0)
        self.rightmost = right.lefts.pop(0) if right.lefts else right.rightmost
        return True

    def merge_with_right(self, sep_from_parent: int, right: InternalNode) -> None:
        self.keys.append(sep_from_parent)
        self.keys.extend(right.keys)

        self.lefts.append(self.rightmost)
        self.lefts.extend(right.lefts)

        self.rightmost = right.rightmost

