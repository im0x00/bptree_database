# tests/test_stress_large.py
from tree.bplustree import BPlusTree
from pathlib import Path

def test_sequential_inserts_and_range(tmp_path):
    idx = tmp_path / "bptree_big.dat"
    N = 5000  # 늘리고 싶으면 여기 숫자 올리세요 (주의: 실행시간 증가)

    t = BPlusTree()
    try:
        # larger node size to test internal node behavior but still cause splits
        t.create(str(idx), b=32)

        # insert sequential keys
        for k in range(N):
            t.insert(k, k)

        # verify full range yields all keys in order
        pairs = list(t.range(0, N - 1))
        assert len(pairs) == N
        for i, (k, v) in enumerate(pairs):
            assert k == i
            assert v == i

        # persistence check
        t.close()
        t = BPlusTree()
        t.open(str(idx))
        pairs = list(t.range(0, N - 1))
        assert len(pairs) == N
        for i, (k, v) in enumerate(pairs):
            assert k == i and v == i
    finally:
        try:
            t.close()
        except Exception:
            pass
        try:
            Path(str(idx)).unlink()
        except Exception:
            pass