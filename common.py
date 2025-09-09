# bptree/common.py

from dataclasses import dataclass
from typing import Dict
import math

# --- Layout & encoding ---
ENDIAN = 'little'           # use little-endian everywhere
INT64 = 8
INT32 = 4

MAGIC = b'BPT1'
VERSION = 0x0001

TYPE_INTERNAL = 1
TYPE_LEAF = 2
TYPE_FREE = 255

PAGE0_HEADER_FIXED = 64     # your design reserves first 64 bytes in page0 for header

# Offsets inside page0 (following your spec)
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

# --- utilities ---
def round_up_to_multiple(x: int, m: int) -> int:
    return ((x + m - 1) // m) * m

def calc_page_size(b: int) -> int:
    """
    Compute PAGE_SIZE >= both internal and leaf needs, rounded up to 4096.
    """
    if b < 2:
        raise ValueError("b must be >= 2")
    need_internal = 16 + (b - 1) * 12
    need_leaf     = 16 + (b - 1) * 16
    raw = max(need_internal, need_leaf)
    return round_up_to_multiple(raw, 4096)

# helper to encode ints into a bytearray at offset
def write_int(buf: bytearray, off: int, value: int, width: int):
    buf[off:off+width] = value.to_bytes(width, ENDIAN, signed=True)

def read_int(buf: bytes, off: int, width: int) -> int:
    return int.from_bytes(buf[off:off+width], ENDIAN, signed=True)

# --- header pack/unpack (page_size must be known when creating) ---
def pack_header(page_size: int, b: int, root_page_id: int = -1,
                height: int = 0, key_count: int = 0, node_count: int = 0,
                free_head: int = -1, leftmost_leaf: int = -1) -> bytes:
    buf = bytearray(page_size)
    # magic (4)
    buf[OFF_MAGIC:OFF_MAGIC+4] = MAGIC
    write_int(buf, OFF_VERSION, VERSION, 2)
    write_int(buf, OFF_RESERVED1, 0, 2)
    write_int(buf, OFF_PAGE_SIZE, page_size, 4)
    write_int(buf, OFF_B, b, 4)
    write_int(buf, OFF_ROOT_PAGE, root_page_id, 4)
    write_int(buf, OFF_HEIGHT, height, 2)
    write_int(buf, OFF_RESERVED2, 0, 2)
    write_int(buf, OFF_KEY_COUNT, key_count, 8)
    write_int(buf, OFF_NODE_COUNT, node_count, 4)
    write_int(buf, OFF_FREE_HEAD, free_head, 4)
    write_int(buf, OFF_LEFTMOST, leftmost_leaf, 4)
    # rest already zeroed (reserved)
    return bytes(buf)

def unpack_header(buf: bytes) -> Dict:
    if len(buf) < PAGE0_HEADER_FIXED:
        raise ValueError("buffer too small for header")
    magic = buf[OFF_MAGIC:OFF_MAGIC+4]
    if magic != MAGIC:
        raise ValueError("bad magic")
    version = read_int(buf, OFF_VERSION, 2)
    page_size = read_int(buf, OFF_PAGE_SIZE, 4)
    b = read_int(buf, OFF_B, 4)
    root_page_id = read_int(buf, OFF_ROOT_PAGE, 4)
    height = read_int(buf, OFF_HEIGHT, 2)
    key_count = read_int(buf, OFF_KEY_COUNT, 8)
    node_count = read_int(buf, OFF_NODE_COUNT, 4)
    free_head = read_int(buf, OFF_FREE_HEAD, 4)
    leftmost_leaf = read_int(buf, OFF_LEFTMOST, 4)
    return {
        "version": version,
        "page_size": page_size,
        "b": b,
        "root_page_id": root_page_id,
        "height": height,
        "key_count": key_count,
        "node_count": node_count,
        "free_head": free_head,
        "leftmost_leaf": leftmost_leaf,
    }