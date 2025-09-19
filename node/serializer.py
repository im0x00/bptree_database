# tree/serializer.py
from typing import Final

from tree.error import CorruptionError
from node.node import LeafNode, InternalNode
from storage.common import TYPE_INTERNAL, TYPE_LEAF, TYPE_FREE, CH_TYPE, CH_HDR_SIZE, INTERNAL_ENTRY_SIZE, \
    LEAF_ENTRY_SIZE, int_to_bytes, bytes_to_int, read_int, write_int, INT64
import struct

# Use struct.Struct objects so tests can check .pack_into / .unpack_from
HDR = struct.Struct("<BBHiQ")   # type :1, flags:1, m:2, r:4(signed), reserved:8  -> 16 bytes
LEAF_E = struct.Struct("<qq")   # key:int64, val:int64 -> 16 bytes per leaf entry
INT_E = struct.Struct("<qi")      # 12B per internal entry: key:int64, left:int32

class Serializer:
    LEAF: Final[int] = TYPE_LEAF
    INTERNAL: Final[int] = TYPE_INTERNAL
    FREE: Final[int] = TYPE_FREE

    def peek_type(self, page: bytes) -> int:
        return page[CH_TYPE]

    def encode_leaf(self, node: LeafNode, page_size: int) -> bytes:
        m = len(node.keys)
        if len(node.vals) != m:
            raise ValueError("len(vals) must equal len(keys)")
        cap = self.get_capacity_leaf(page_size)
        if m > cap:
            raise ValueError("node too big for page")
        # ascending check
        if any(a >= b for a, b in zip(node.keys, node.keys[1:])):
            raise ValueError("keys must be strictly ascending")

        result_buf = bytearray(page_size)
        HDR.pack_into(result_buf, 0, TYPE_LEAF, 0, m, node.right, 0)
        off = HDR.size
        for k, v in zip(node.keys, node.vals):
            LEAF_E.pack_into(result_buf, off, int(k), int(v))
            off += LEAF_E.size
        return bytes(result_buf)

    def decode_leaf(self, page: bytes, page_size: int) -> LeafNode:
        if len(page) != page_size:
            raise IOError("short read")
        typ, flags, m, r, _ = struct.unpack_from("<BBHiQ", page, 0)
        if typ != TYPE_LEAF:
            raise CorruptionError("not leaf")
        cap = self.get_capacity_leaf(page_size)
        if m > cap:
            raise CorruptionError("m exceeds capacity")
        keys = []
        vals = []
        off = HDR.size
        for _ in range(m):
            k, v = LEAF_E.unpack_from(page, off)
            keys.append(k)
            vals.append(v)
            off += LEAF_E.size
        if any(a >= b for a, b in zip(keys, keys[1:])):
            raise CorruptionError("keys not strictly ascending")

        node = LeafNode.from_parts(keys, vals, right=r)
        return node


    def encode_internal(self, node: InternalNode, page_size: int) -> bytes:
        m = len(node.keys)
        if len(node.lefts) != m:
            raise ValueError("len(lefts) must equal len(keys)")
        cap = self.get_capacity_internal(page_size)
        if m > cap:
            raise ValueError("node too big for page")
        if any(a >= b for a, b in zip(node.keys, node.keys[1:])):
            raise ValueError("keys must be strictly ascending")

        buf = bytearray(page_size)
        HDR.pack_into(buf, 0, 1, 0, m, node.rightmost, 0)
        off = HDR.size
        for k, left in zip(node.keys, node.lefts):
            INT_E.pack_into(buf, off, int(k), int(left))
            off += INT_E.size
        return bytes(buf)


    def decode_internal(self, buf: bytes, page_size: int) -> InternalNode:
        if len(buf) != page_size:
            raise IOError("short read")
        typ, flags, m, r, _ = HDR.unpack_from(buf, 0)
        if typ != TYPE_INTERNAL:
            raise CorruptionError("not internal")
        cap = self.get_capacity_internal(page_size)
        if m > cap:
            raise CorruptionError("m exceeds capacity")

        keys = []
        lefts = []
        off = HDR.size
        for _ in range(m):
            k, left = INT_E.unpack_from(buf, off)
            keys.append(k)
            lefts.append(left)
            off += INT_E.size
        if any(a >= b for a, b in zip(keys, keys[1:])):
            raise CorruptionError("keys not strictly ascending")

        node = InternalNode.from_parts(keys, lefts, r)
        return node


    # ---------------------------
    # Capacity & layout helpers
    # ---------------------------

    def get_capacity_internal(self, page_size: int) -> int:
        """
        Maximum number of internal entries (m) that fit in a page.
        We reserve CH_HDR_SIZE bytes for the common header, then pack (key:int64 + left:int32) entries.
        Returns floor((page_size - CH_HDR_SIZE) / INTERNAL_ENTRY_SIZE).
        """
        if page_size <= CH_HDR_SIZE:
            return 0
        return (page_size - CH_HDR_SIZE) // INTERNAL_ENTRY_SIZE

    def get_capacity_leaf(self, page_size: int) -> int:
        """
        Maximum number of leaf entries that fit in a page.
        Returns floor((page_size - CH_HDR_SIZE) / LEAF_ENTRY_SIZE).
        """
        if page_size <= CH_HDR_SIZE:
            return 0
        return (page_size - CH_HDR_SIZE) // LEAF_ENTRY_SIZE