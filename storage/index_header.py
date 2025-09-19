# bptree/storage/index_header.py  (권장 위치)
from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Dict, BinaryIO, Optional
import os

from storage.common import (
    ENDIAN, MAGIC, VERSION, PAGE0_HEADER_FIXED,
    OFF_MAGIC, OFF_VERSION, OFF_PAGE_SIZE, OFF_B, OFF_ROOT_PAGE,
    OFF_HEIGHT, OFF_KEY_COUNT, OFF_NODE_COUNT, OFF_FREE_HEAD, OFF_LEFTMOST,
    write_int, read_int, round_up_to_multiple,
)

@dataclass
class IndexHeader:
    page_size: int
    b: int
    root_page_id: int
    height: int
    key_count: int
    node_count: int
    free_head: int
    leftmost_leaf: int

    @staticmethod
    def init(page_size: int, b: int) -> "IndexHeader":
        hdr = IndexHeader(
            page_size=page_size, b=b,
            root_page_id=-1, height=0,
            key_count=0, node_count=0,
            free_head=-1, leftmost_leaf=-1
        )
        hdr.validate()
        return hdr

    @property
    def is_empty(self) -> bool:
        return self.height == 0 or self.key_count == 0

    def validate(self) -> None:
        if self.b < 2:
            raise ValueError("b must be >= 2")
        if self.page_size % 4096 != 0:
            raise ValueError("page_size must be multiple of 4096")
        if self.height == 0:
            if not (self.root_page_id == -1 and self.key_count == 0):
                pass
        else:
            if self.root_page_id < 0:
                raise ValueError("non-empty tree must have valid root_page_id")

    # ---------- encode/decode ----------
    def to_bytes(self) -> bytes:
        self.validate()
        buf = bytearray(self.page_size)
        # magic/version
        buf[OFF_MAGIC:OFF_MAGIC+4] = MAGIC
        write_int(buf, OFF_VERSION, VERSION, 2)
        write_int(buf, 6, 0, 2)  # reserved
        # header fields
        write_int(buf, OFF_PAGE_SIZE, self.page_size, 4)
        write_int(buf, OFF_B, self.b, 4)
        write_int(buf, OFF_ROOT_PAGE, self.root_page_id, 4)
        write_int(buf, OFF_HEIGHT, self.height, 2)
        write_int(buf, 22, 0, 2)  # reserved
        write_int(buf, OFF_KEY_COUNT, self.key_count, 8)
        write_int(buf, OFF_NODE_COUNT, self.node_count, 4)
        write_int(buf, OFF_FREE_HEAD, self.free_head, 4)
        write_int(buf, OFF_LEFTMOST, self.leftmost_leaf, 4)
        return bytes(buf)

    @staticmethod
    def from_bytes(buf: bytes) -> "IndexHeader":
        if len(buf) < PAGE0_HEADER_FIXED:
            raise ValueError("buffer too small for header")
        if buf[OFF_MAGIC:OFF_MAGIC+4] != MAGIC:
            raise ValueError("bad magic")
        page_size = read_int(buf, OFF_PAGE_SIZE, 4)
        if len(buf) < page_size:
            raise ValueError("incomplete page0 buffer")
        hdr = IndexHeader(
            page_size=page_size,
            b=read_int(buf, OFF_B, 4),
            root_page_id=read_int(buf, OFF_ROOT_PAGE, 4),
            height=read_int(buf, OFF_HEIGHT, 2),
            key_count=read_int(buf, OFF_KEY_COUNT, 8),
            node_count=read_int(buf, OFF_NODE_COUNT, 4),
            free_head=read_int(buf, OFF_FREE_HEAD, 4),
            leftmost_leaf=read_int(buf, OFF_LEFTMOST, 4),
        )
        hdr.validate()
        return hdr

    # ---------- fd I/O ----------
    @staticmethod
    def read(fd: BinaryIO) -> "IndexHeader":
        # 1) 최소 64바이트로 page_size 파악
        fd.seek(0, os.SEEK_SET)
        head64 = fd.read(PAGE0_HEADER_FIXED)
        if len(head64) < PAGE0_HEADER_FIXED:
            raise IOError("short read of header fixed area")
        if head64[OFF_MAGIC:OFF_MAGIC+4] != MAGIC:
            raise ValueError("bad magic")
        page_size = read_int(head64, OFF_PAGE_SIZE, 4)
        # 2) page0 전체 재독
        fd.seek(0, os.SEEK_SET)
        full = fd.read(page_size)
        if len(full) < page_size:
            raise IOError("short read of page0")
        return IndexHeader.from_bytes(full)

    def write(self, fd: BinaryIO, do_fsync: bool = True) -> None:
        buf = self.to_bytes()
        fd.seek(0, os.SEEK_SET)
        n = fd.write(buf)
        if n != len(buf):
            raise IOError("short write of header")
        fd.flush()
        if do_fsync:
            os.fsync(fd.fileno())

# ---------- page size policy ----------
def calc_page_size(b: int) -> int:
    """
    Compute page size so both internal/leaf fit b-1 entries.
    Rounded up to 4096.
    """
    if b < 2:
        raise ValueError("b must be >= 2")
    need_internal = 16 + (b - 1) * 12
    need_leaf     = 16 + (b - 1) * 16
    raw = max(need_internal, need_leaf)
    return round_up_to_multiple(raw, 4096)