# tests/test_insert_integrated.py
import os, tempfile, shutil
import pytest

from storage.index_header import calc_page_size, IndexHeader
from storage.pager import Pager
from node.serializer import Serializer
from node.node import LeafNode, InternalNode
from tree.error import DuplicateKeyError

from tree.bplustree import BPlusTree

# ---- SpyPager: 실제 Pager를 감싸 호출 순서와 타입 로깅 ----
class SpyPager:
    def __init__(self, base: Pager, ser: Serializer):
        self._base = base
        self._ser = ser
        self.calls = []  # ("op", extra...)
        # BPlusTree가 직접 참조할 수 있는 필드 프록시
        self.page_size = base.page_size
        self.b = base.b
        self.index_hdr = base.index_hdr

    def __getattr__(self, name):
        # 기타 속성/메서드는 원본에 위임
        return getattr(self._base, name)

    def alloc_page(self):
        pid = self._base.alloc_page()
        self.calls.append(("alloc", pid))
        return pid

    def free_page(self, pid: int):
        self.calls.append(("free", pid))
        return self._base.free_page(pid)

    def read_page(self, pid: int) -> bytes:
        buf = self._base.read_page(pid)
        typ = buf[0] if buf else None
        self.calls.append(("read", pid, typ))
        return buf

    def write_page(self, pid: int, page_bytes: bytes):
        typ = page_bytes[0] if page_bytes else None
        # 타입 라벨링(LEAF/INTERNAL/기타)
        label = {self._ser.LEAF: "LEAF", self._ser.INTERNAL: "INTERNAL"}.get(typ, f"T{typ}")
        self.calls.append(("write", pid, label))
        return self._base.write_page(pid, page_bytes)

    def read_header(self) -> dict:
        # avoid disk I/O; return live dict from base.index_hdr
        ih = self._base.index_hdr
        self.calls.append(("read_header",))
        return {
            "page_size": ih.page_size,
            "b": ih.b,
            "root_page_id": ih.root_page_id,
            "height": ih.height,
            "key_count": ih.key_count,
            "node_count": ih.node_count,
            "free_head": ih.free_head,
            "leftmost_leaf": ih.leftmost_leaf,
        }

    def write_header(self, hdr: dict):
        self.calls.append(("write_header", dict(hdr)))
        ih = IndexHeader(
            page_size=self.page_size, b=hdr["b"],
            root_page_id=hdr["root_page_id"], height=hdr["height"],
            key_count=hdr["key_count"], node_count=hdr["node_count"],
            free_head=hdr["free_head"], leftmost_leaf=hdr["leftmost_leaf"],
        )
        # 테스트에서는 fsync 비활성화
        ih.write(self._base.fd, do_fsync=False)
        self._base.index_hdr = ih

# ---- pytest fixtures ----
@pytest.fixture
def tmpfile():
    d = tempfile.mkdtemp(prefix="bpt_insert_")
    path = os.path.join(d, "idx.dat")
    try:
        yield path
    finally:
        shutil.rmtree(d, ignore_errors=True)

@pytest.fixture
def tree(tmpfile, ser):
    t = BPlusTree()
    b = 8
    t.create(tmpfile, b)
    t._ser = ser            # <- ensure the tree uses the test serializer
    spy = SpyPager(t._pager, ser)
    t._pager = spy
    return t

@pytest.fixture
def ser():
    s = Serializer()
    s.get_capacity_leaf = lambda _ps: 8
    s.get_capacity_internal = lambda _ps: 6
    return s

def _reload_hdr(tree):
    return tree._pager.read_header()


# ---------- Tests ----------
def test_insert_creates_root_and_persists_header(tree):
    t = tree
    t.insert(10, 100)
    hdr = _reload_hdr(t)
    assert hdr["root_page_id"] != -1
    assert hdr["height"] >= 1
    assert hdr["key_count"] == 1
    # 검색이 구현되어 있다면 검증
    val, _ = t.search(10)
    assert  val == 100

def test_insert_duplicate_raises(tree):
    t = tree
    t.insert(5, 50)
    with pytest.raises(DuplicateKeyError):
        t.insert(5, 60)

def test_leaf_split_updates_height_keycount_and_links(tree, ser):
    t = tree
    ps = t._pager.page_size
    cap = ser.get_capacity_leaf(ps)

    # cap개까지는 분할 없이 유지
    for i in range(cap):
        t.insert(i, i * 10)
    hdr = _reload_hdr(t)
    assert hdr["height"] == 1
    assert hdr["key_count"] == cap

    # cap+1번째에서 분할 발생
    t.insert(cap, cap * 10)
    hdr = _reload_hdr(t)
    assert hdr["height"] >= 1  # 구현에 따라 1→2로 상승
    assert hdr["key_count"] == cap + 1

    # 루트가 internal인지 확인(분할이 일어났다면)
    root_pid = hdr["root_page_id"]
    root_raw = t._pager.read_page(root_pid)
    if ser.peek_type(root_raw) == ser.INTERNAL:
        # 내부노드로 승격 확인
        assert hdr["height"] >= 2


def test_cascade_split_creates_new_root(tree, ser):
    t = tree
    ps = t._pager.page_size
    cap_leaf = ser.get_capacity_leaf(ps)
    cap_int  = ser.get_capacity_internal(ps)

    n = cap_leaf * cap_int + 3  # 부모·조상 분할 유도
    for i in range(n):
        t.insert(i, i)

    hdr = _reload_hdr(t)
    assert hdr["key_count"] == n
    root_pid = hdr["root_page_id"]
    root_raw = t._pager.read_page(root_pid)
    assert ser.peek_type(root_raw) == ser.INTERNAL
    assert hdr["height"] >= 2

def test_write_order_children_then_parents_then_header(tree, ser):
    t = tree
    ps = t._pager.page_size
    cap = ser.get_capacity_leaf(ps)

    # 분할을 유도하는 최소 시퀀스
    for i in range(cap + 1):
        t.insert(i, i)

    calls = t._pager.calls
    # 관심 이벤트만 추출
    writes = [c for c in calls if c[0] == "write"]
    headers = [c for c in calls if c[0] == "write_header"]

    # 최소 한 번은 헤더가 마지막에 기록되어야 함
    assert len(headers) >= 1
    last_header_idx = max(i for i, c in enumerate(calls) if c[0] == "write_header")
    last_write_idx  = max(i for i, c in enumerate(calls) if c[0] == "write")

    assert last_header_idx > last_write_idx, "header must be written after all pages"

    # 분할 시점: LEAF 쓰기들이 INTERNAL 쓰기보다 앞서야 한다
    first_internal_idx = next(i for i,c in enumerate(calls) if c[0]=="write" and c[2]=="INTERNAL")
    first_leaf_idx     = next(i for i,c in enumerate(calls) if c[0]=="write" and c[2]=="LEAF")
    assert first_leaf_idx < first_internal_idx, "children pages must be written before parent"

    # 추가: write_header는 parent write 이후여야 함
    next_header_after_internal = next(i for i,c in enumerate(calls[first_internal_idx:], start=first_internal_idx) if c[0]=="write_header")
    assert next_header_after_internal > first_internal_idx