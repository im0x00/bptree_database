import os, sys
import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path: sys.path.insert(0, ROOT)

from storage.index_header import IndexHeader, calc_page_size
from storage.common import round_up_to_multiple
from storage.common import CH_TYPE, TYPE_FREE
from storage.index_header import IndexHeader
from storage.pager import Pager

def test_calc_page_size_rounds_and_meets_capacity():
    for b in [2, 8, 32, 64, 128]:
        ps = calc_page_size(b)
        assert ps % 4096 == 0
        assert ps >= max(16 + (b-1)*12, 16 + (b-1)*16)

def test_header_roundtrip(tmp_path):
    page_size = 4096
    p = tmp_path / "hdr.dat"
    with open(p, "wb") as f:
        f.write(b"\x00"*page_size)
    ih = IndexHeader.init(page_size, b=64)
    ih.root_page_id = 123
    ih.height = 2
    ih.key_count = 456
    ih.node_count = 10
    ih.free_head = -1
    ih.leftmost_leaf = 7
    with open(p, "r+b") as f:
        ih.write(f, do_fsync=False)
        read_back = IndexHeader.read(f)
    assert read_back == ih

def test_pager_alloc_write_read_freelist_truncate(tmp_path):
    p = tmp_path / "idx.dat"
    pg = Pager(str(p), b=64, create=True)
    ps = pg.page_size

    # allocate 3 pages, write markers
    pids = [pg.alloc_page() for _ in range(3)]
    for i, pid in enumerate(pids):
        buf = bytearray(ps); buf[0] = 42+i
        pg.write_page(pid, bytes(buf))
    # read back
    for i, pid in enumerate(pids):
        assert pg.read_page(pid)[0] == 42+i

    # free last 2, then alloc should reuse them (LIFO on our simple push/pop)
    pg.free_page(pids[2]); pg.free_page(pids[1])
    r1 = pg.alloc_page(); r2 = pg.alloc_page()
    assert set([r1, r2]) == set([pids[1], pids[2]])

    # mark them free again and truncate tail
    pg.free_page(r1); pg.free_page(r2)
    pg.truncate_tail()  # should shrink if the tail is all FREE
    sz = os.fstat(pg.fd.fileno()).st_size
    assert sz % ps == 0
    pg.close()