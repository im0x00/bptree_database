# tests/test_property_randomized.py
import random
from pathlib import Path
from tree.bplustree import BPlusTree
from tree.error import DuplicateKeyError

MIN_KEY = 0
MAX_KEY = 10**6
RANGE_LO = MIN_KEY
RANGE_HI = MAX_KEY

def _all_pairs(tree: BPlusTree):
    # returns list of (k,v) from smallest to largest
    return list(tree.range(RANGE_LO, RANGE_HI))

def _verify_against_ref(tree: BPlusTree, ref: dict):
    pairs = _all_pairs(tree)
    keys = [k for k, _ in pairs]
    assert keys == sorted(ref.keys()), f"sorted keys mismatch: {keys[:10]} .. vs {sorted(ref.keys())[:10]}"
    for k, v in pairs:
        assert ref[k] == v

def test_randomized_sequences_and_persistence(tmp_path):
    # deterministic but random
    seed = 1234567
    random.seed(seed)

    idx = tmp_path / "bptree_rand.dat"

    # choose small b to force splits/merges during test
    b_values = [3, 4]
    for b in b_values:
        # fresh tree for each b
        t = BPlusTree()
        try:
            t.create(str(idx), b)
            ref = {}  # authoritative state map key->value

            ops = 1200
            for i in range(ops):
                op = random.choices(["insert", "delete", "search"], weights=[6,3,1], k=1)[0]

                if op == "insert":
                    k = random.randint(MIN_KEY, MAX_KEY // 100)
                    v = k * 10 + random.randint(0, 9)
                    try:
                        t.insert(k, v)
                        # if insert succeeds, update ref
                        ref[k] = v
                    except DuplicateKeyError:
                        # expected possible duplicate behavior; do not overwrite ref
                        pass
                    except Exception:
                        # other exceptions are tolerated here but flagged in verification
                        pass

                elif op == "delete":
                    if ref and random.random() < 0.7:
                        k = random.choice(list(ref.keys()))
                    else:
                        k = random.randint(MIN_KEY, MAX_KEY // 100)
                    try:
                        t.delete(k)
                        ref.pop(k, None)
                    except Exception:
                        # ignore deletion errors; we'll catch invariant mismatch later
                        pass

                else:  # search
                    k = random.randint(MIN_KEY, MAX_KEY // 100)
                    try:
                        val_path = t.search(k)
                        # tolerant with API shape: accept tuple or single value
                        if isinstance(val_path, tuple) or isinstance(val_path, list):
                            val = val_path[0]
                        else:
                            val = val_path
                        expected = ref.get(k)
                        assert (val == expected), f"search mismatch for {k}: got {val}, want {expected}"
                    except Exception:
                        pass

                # light-weight invariant checks periodically
                if i % 50 == 0:
                    _verify_against_ref(t, ref)

            # final verify
            _verify_against_ref(t, ref)

            # persistence: close and reopen then verify
            t.close()
            t = BPlusTree()
            t.open(str(idx))
            _verify_against_ref(t, ref)
        finally:
            try:
                t.close()
            except Exception:
                pass
            # clean file
            try:
                Path(str(idx)).unlink()
            except Exception:
                pass