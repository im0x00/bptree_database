import os, sys
import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path: sys.path.insert(0, ROOT)

from node.node import LeafNode, InternalNode
from node.serializer import Serializer
from storage.index_header import calc_page_size

def test_leaf_encode_decode_and_capacity():
    ser = Serializer()
    ps = calc_page_size(64)
    leaf = LeafNode.from_parts([1,3,5], [10,30,50], right=-1)
    buf = ser.encode_leaf(leaf, ps)
    got = ser.decode_leaf(buf, ps)
    assert got.keys == [1,3,5]
    assert got.vals == [10,30,50]
    assert ser.get_capacity_leaf(ps) >= 3

def test_internal_encode_decode_and_capacity():
    ser = Serializer()
    ps = calc_page_size(64)
    node = InternalNode.from_parts([10, 20], [2, 5], rightmost=9)
    buf = ser.encode_internal(node, ps)
    got = ser.decode_internal(buf, ps)
    assert got.keys == [10,20]
    assert got.lefts == [2,5]
    assert got.rightmost == 9
    assert ser.get_capacity_internal(ps) >= 2

def test_route_basic():
    n = InternalNode.from_parts([10, 20, 30], [100, 200, 300], rightmost=400)
    assert n.route(0) == 100
    assert n.route(10) == 100
    assert n.route(19) == 200
    assert n.route(20) == 200
    assert n.route(100) == 400