# pager/pager.py
"""
	1.	Open/create the file and ensure page 0 contains a valid header.
	2.	Read/write whole pages (read_page(pid), write_page(pid, bytes)).
	3.	Allocate pages: pop from free list or append a new page at EOF.
	4.	Free pages: mark page as FREE and push onto free list.
	5.	Truncate trailing free pages (shrink file) when possible.
	6.	Expose header read/write helpers (read_header(), write_header(dict)).
"""
import os
from typing import Optional

from storage.common import CH_R, CH_TYPE, TYPE_FREE
from storage.index_header import IndexHeader, calc_page_size

class Pager:
    def __init__(self, path: str, b: Optional[int] = None, create: bool = False):
        """
        SRP: 페이지 I/O와 free-list만 책임진다.
        헤더의 encode/decode/I/O는 storage.index_header가 책임.
        """
        if create:
            if b is None:
                raise FileExistsError("b required when create=True")
            mode = 'w+b'
            self.fd = open(path, mode)
            page_size = calc_page_size(b)
            self.index_hdr = IndexHeader.init(page_size, b)
            self.index_hdr.write(self.fd, do_fsync=True)
        else:
            self.fd = open(path, 'r+b')
            self.index_hdr = IndexHeader.read(self.fd)
        self.page_size = self.index_hdr.page_size
        self.b = self.index_hdr.b
        self._zero_page = bytes(self.page_size)
        # 파일 크기 정합성
        sz = os.fstat(self.fd.fileno()).st_size
        if sz % self.page_size != 0:
            raise RuntimeError("file size not multiple of page_size")

    def _pread(self, offset: int, size: int) -> bytes:
        self.fd.seek(offset, os.SEEK_SET)
        buf = self.fd.read(size)
        if len(buf) != size:
            raise IOError("short read")
        return buf

    def _pwrite(self, offset: int, data: bytes):
        if len(data) != self.page_size:
            raise ValueError("page write must be page_size")
        self.fd.seek(offset, os.SEEK_SET)
        self.fd.write(data)

    def close(self):
        if self.fd:
            self.fd.flush()
            self.fd.close()
            self.fd = None

    def page_exists(self, pid: int) -> bool:
        if pid < 0:
            return False
        off = pid * self.page_size
        sz = os.fstat(self.fd.fileno()).st_size
        return off + self.page_size <= sz

    # ---- Header I/O: index_header에 위임 ----
    def read_header(self) -> dict:
        # 외부에 dict 형태로 내보내되, 내부 캐시도 갱신
        hdr = IndexHeader.read(self.fd)
        self.index_hdr = hdr
        return {
            "page_size": hdr.page_size,
            "b": hdr.b,
            "root_page_id": hdr.root_page_id,
            "height": hdr.height,
            "key_count": hdr.key_count,
            "node_count": hdr.node_count,
            "free_head": hdr.free_head,
            "leftmost_leaf": hdr.leftmost_leaf,
        }

    def write_header(self, hdr: dict):
        # dict로 들어와도 IndexHeader 객체로 만들어 검증 후 쓰기
        if isinstance(hdr, IndexHeader):
            ih = hdr
        else:
            d = dict(hdr)
            ih = IndexHeader(
                page_size=self.page_size,
                b=d["b"],
                root_page_id=d["root_page_id"],
                height=d["height"],
                key_count=d["key_count"],
                node_count=d["node_count"],
                free_head=d.get("free_head", -1),
                leftmost_leaf=d.get("leftmost_leaf", -1),
            )

        # 일관성 체크
        if ih.page_size != self.page_size:
            raise ValueError("header page_size mismatch")

        # 실제 쓰기
        ih.write(self.fd, do_fsync=True)
        self.index_hdr = ih  # 캐시 갱신: 존재한다면



    # ---- Page I/O ----
    def read_page(self, pid: int) -> bytes:
        off = pid * self.page_size
        return self._pread(off, self.page_size)

    def write_page(self, pid: int, page_bytes: bytes):
        if len(page_bytes) != self.page_size:
            raise ValueError("page write must be page_size")
        off = pid * self.page_size
        self._pwrite(off, page_bytes)

    # ---- Allocation / Free list ----
    def alloc_page_append(self) -> int:
        """
        EOF에 0으로 채운 새 페이지를 추가한다. 헤더 메타 갱신은 호출자가 한다.
        """
        sz = os.fstat(self.fd.fileno()).st_size
        pid = sz // self.page_size
        self._pwrite(pid * self.page_size, self._zero_page)
        self.fd.flush()
        return pid

    def alloc_page(self) -> int:
        """
        free list에서 pop 시도, 없으면 append.
        pop되면 헤더 free_head를 업데이트하고, 페이지를 zero-fill로 클리어.
        """
        hdr = self.read_header()  # 최신 free_head 사용
        free_head = hdr["free_head"]
        while free_head != -1 and self.page_exists(free_head):
            free_buf = self._pread(free_head * self.page_size, self.page_size)
            next_free = int.from_bytes(free_buf[CH_R:CH_R+4], "little", signed=True)

            if free_buf[CH_TYPE] == TYPE_FREE:
                self._pwrite(free_head * self.page_size, self._zero_page)
                hdr["free_head"] = next_free if (next_free != -1 and self.page_exists(next_free)) else -1
                self.write_header(hdr)
                return free_head

            if not (next_free == -1 or self.page_exists(next_free)):
                break
            free_head = next_free
        return self.alloc_page_append()

    def free_page(self, pid: int):
        if pid <= 0:
            raise ValueError("cannot free header or invalid pid")
        if not self.page_exists(pid):
            raise RuntimeError(f"freeing non-existent page {pid}")

        cur = self._pread(pid * self.page_size, self.page_size)
        if cur[CH_TYPE] == TYPE_FREE:
            raise RuntimeError(f"double free detected for pid {pid}")

        hdr = self.read_header()
        old_head = hdr["free_head"]

        buf = bytearray(self.page_size)
        buf[CH_TYPE] = TYPE_FREE
        buf[CH_R:CH_R+4] = int(old_head).to_bytes(4, "little", signed=True)
        self._pwrite(pid * self.page_size, bytes(buf))

        hdr["free_head"] = pid
        self.write_header(hdr)

    def truncate_tail(self):
        """
        가장 뒤쪽 연속 FREE 페이지를 잘라 파일 축소.
        free list 재연결 포함.
        """
        hdr = self.read_header()
        if hdr["free_head"] == -1:
            return

        sz = os.fstat(self.fd.fileno()).st_size
        total_pages = sz // self.page_size
        if total_pages <= 1:
            return

        # free set 구성
        free_pages = set()
        current = hdr["free_head"]
        visited = set()
        while current != -1 and self.page_exists(current):
            if current in visited:
                break  # cycle 방어
            visited.add(current)
            free_pages.add(current)
            free_buf = self._pread(current * self.page_size, self.page_size)
            current = int.from_bytes(free_buf[CH_R:CH_R+4], "little", signed=True)

        # 뒤에서부터 연속 FREE 줄이기
        new_total = total_pages
        while new_total > 1 and (new_total - 1) in free_pages:
            new_total -= 1

        if new_total < total_pages:
            new_size = new_total * self.page_size
            self.fd.truncate(new_size)
            self.fd.flush()
            os.fsync(self.fd.fileno())

            remaining = sorted(pid for pid in free_pages if pid < new_total)
            if remaining:
                hdr["free_head"] = remaining[0]
                for i, p in enumerate(remaining):
                    nxt = remaining[i+1] if i+1 < len(remaining) else -1
                    buf = bytearray(self.page_size)
                    buf[CH_TYPE] = TYPE_FREE
                    buf[CH_R:CH_R+4] = int(nxt).to_bytes(4, "little", signed=True)
                    self._pwrite(p * self.page_size, bytes(buf))
            else:
                hdr["free_head"] = -1

            self.write_header(hdr)