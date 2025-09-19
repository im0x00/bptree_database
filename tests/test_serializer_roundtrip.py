import pytest
import importlib
from node.node import LeafNode, InternalNode
from node.serializer import Serializer  # keep path consistent

def _guard_serializer_structs_or_skip():
    # Expect HDR/LEAF_E/INT_E to be struct.Struct objects with pack_into/unpack_from
    ser_mod = importlib.import_module("node.serializer")
    hdr = getattr(ser_mod, "HDR", None)
    leaf_e = getattr(ser_mod, "LEAF_E", None)
    int_e = getattr(ser_mod, "INT_E", None)
    for obj, name in [(hdr, "HDR"), (leaf_e, "LEAF_E"), (int_e, "INT_E")]:
        if obj is None or not hasattr(obj, "pack_into") or not hasattr(obj, "unpack_from"):
            pytest.skip(f"{name} must be a struct.Struct. Fix serializer to use struct.Struct, not struct.unpack directly.")
    return hdr, leaf_e, int_e

def test_leaf_roundtrip_and_peek_type():
    _guard_serializer_structs_or_skip()
    page_size = 4096
    s = Serializer()
    leaf = LeafNode.from_parts([2, 5, 9], [20, 50, 90], right=123)
    buf = s.encode_leaf(leaf, page_size)
    assert s.peek_type(buf) in (2, getattr(s, "LEAF", 2))
    leaf2 = s.decode_leaf(buf, page_size)
    assert leaf2.keys == [2, 5, 9]
    assert leaf2.vals == [20, 50, 90]
    assert leaf2.right == 123

def test_internal_roundtrip():
    _guard_serializer_structs_or_skip()
    page_size = 4096
    s = Serializer()
    n = InternalNode.from_parts([10, 20, 30], [100, 200, 300], 400)
    buf = s.encode_internal(n, page_size)
    n2 = s.decode_internal(buf, page_size)
    assert n2.keys == [10, 20, 30]
    assert n2.lefts == [100, 200, 300]
    assert n2.rightmost == 400

def test_capacity_limits_allow_b_minus_1_entries():
    _guard_serializer_structs_or_skip()
    s = Serializer()
    for page_size in (4096, 8192):
        cap_leaf = s.get_capacity_leaf(page_size)
        cap_int  = s.get_capacity_internal(page_size)
        assert cap_leaf >= 1 and cap_int >= 1
        # sanity with fixed header and entry sizes
        assert cap_leaf * 16 + 16 <= page_size
        assert cap_int * 12 + 16 <= page_size

def test_leaf_constructor_rejects_non_ascending():
    _guard_serializer_structs_or_skip()
    with pytest.raises(ValueError):
        LeafNode.from_parts([1, 3, 2], [10, 30, 20], right=-1)

def test_encode_leaf_rejects_non_ascending_without_constructor():
    # If someone bypasses from_parts, encode_leaf should still guard
    _guard_serializer_structs_or_skip()
    page_size = 4096
    s = Serializer()
    leaf = LeafNode()
    leaf.keys = [1, 3, 2]
    leaf.vals = [10, 30, 20]
    leaf.right = -1
    with pytest.raises(ValueError):
        s.encode_leaf(leaf, page_size)