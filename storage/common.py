# storage/common.py

from dataclasses import dataclass
from typing import Dict
import math
import math
import bisect
from typing import Tuple

# ---------------------------
# Binary layout / constants
# ---------------------------
ENDIAN = 'little'           # use little-endian everywhere for on-disk formats

# integer widths (bytes)
INT64 = 8
INT32 = 4
INT16 = 2
INT8  = 1

# file-level header constants (page 0)
MAGIC = b'BPT1'
VERSION = 0x0001

TYPE_INTERNAL = 1
TYPE_LEAF     = 2
TYPE_FREE     = 255

# reserve first 64 bytes of page0 for header metadata
PAGE0_HEADER_FIXED = 64

# Offsets inside page0 (these are small and final; keep them stable)
OFF_MAGIC       = 0   # 4
OFF_VERSION     = 4   # 2
OFF_RESERVED1   = 6   # 2
OFF_PAGE_SIZE   = 8   # 4
OFF_B           = 12  # 4
OFF_ROOT_PAGE   = 16  # 4
OFF_HEIGHT      = 20  # 2
OFF_RESERVED2   = 22  # 2
OFF_KEY_COUNT   = 24  # 8
OFF_NODE_COUNT  = 32  # 4
OFF_FREE_HEAD   = 36  # 4
OFF_LEFTMOST    = 40  # 4
# reserved up to 64

# per-page common header (non-page0 pages)
CH_TYPE     = 0   # 1 byte  -> 1=INTERNAL, 2=LEAF, 255=FREE
CH_FLAGS    = 1   # 1 byte
CH_M        = 2   # 2 bytes -> number of entries (uint16)
CH_R        = 4   # 4 bytes -> the 'r' pointer: rightmost child / next leaf / next free
CH_RESERVED = 8   # 8 bytes reserved
CH_HDR_SIZE = 16  # total size of the common header (bytes)

# entry sizes (on-disk)
# internal entry: key:int64 (8) + left_pid:int32 (4) = 12
INTERNAL_ENTRY_SIZE = INT64 + INT32
# leaf entry: key:int64 + value:int64 = 16
LEAF_ENTRY_SIZE = INT64 + INT64

# ---------------------------
# Low-level helpers
# ---------------------------

def round_up_to_multiple(x: int, m: int) -> int:
    """Round x up to the nearest multiple of m."""
    if m <= 0:
        raise ValueError("m must be positive")
    return ((x + m - 1) // m) * m

def round_down_to_multiple(x: int, m: int) -> int:
    """Round x down to the nearest multiple of m."""
    if m <= 0:
        raise ValueError("m must be positive")
    return (x // m) * m

def int_to_bytes(value: int, width: int) -> bytes:
    """Convert signed integer to bytes in the file endianness."""
    return int(value).to_bytes(width, ENDIAN, signed=True)

def bytes_to_int(b: bytes) -> int:
    """Convert bytes (in file endianness) to signed integer."""
    return int.from_bytes(b, ENDIAN, signed=True)

def write_int(buf: bytearray, off: int, value: int, width: int) -> None:
    """Write an integer into a writable buffer at offset. Buffer must be large enough."""
    buf[off:off+width] = int_to_bytes(value, width)

def read_int(buf: bytes, off: int, width: int) -> int:
    """Read signed integer of width bytes from buf at offset."""
    return bytes_to_int(buf[off:off+width])



# ---------------------------
# Small algorithmic helpers
# ---------------------------

def binary_search_keys(keys: list[int], k: int) -> Tuple[int, bool]:
    """
    Find insertion index and presence flag using bisect.
    Returns (idx, found) where idx is bisect_left(keys, k).
    """
    i = bisect.bisect_left(keys, k)
    if i < len(keys) and keys[i] == k:
        return i, True
    return i, False

# ---------------------------
# Validation helpers (used by serializer.decode to sanity-check)
# ---------------------------

def assert_strictly_increasing(keys: list[int]) -> None:
    """Raise AssertionError if keys are not strictly increasing."""
    for i in range(1, len(keys)):
        if not (keys[i-1] < keys[i]):
            raise AssertionError(f"keys not strictly increasing at index {i-1}:{i}")

def assert_non_negative_pid(pid: int) -> None:
    """Simple check for pid validity (caller may accept -1 as sentinel in some places)."""
    if not isinstance(pid, int):
        raise AssertionError("pid must be int")
    # allow -1 sentinel for 'none' in header usage; other code can be stricter

def compute_min_keys_for_b(max_keys: int) -> int:
    """
    Min keys a non-root node should have, given max_keys (b-1).
    For B-tree-like logic: min_keys = ceil(b/2) - 1 when b = max_children.
    If max_keys == 0 something is wrong.
    """
    if max_keys <= 0:
        return 0
    # b (fanout) = max_keys + 1, so min_keys = ceil(b/2) - 1
    b = max_keys + 1
    return math.ceil(b / 2) - 1

# End of file