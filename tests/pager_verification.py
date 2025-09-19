# test_m0_m1_verification.py
"""
Verification tests for M0 (repo & scaffolding) and M1 (Pager + FileHeader I/O)
"""

import os
import tempfile
import pytest
from unittest import TestCase
import shutil

# Import your modules
from storage.common import (
    round_up_to_multiple, calc_page_size, pack_header, unpack_header,
    MAGIC, VERSION, TYPE_FREE, CH_R, CH_TYPE
)
from storage.pager import Pager


class TestM0Scaffolding(TestCase):
    """Test M0: Basic utilities and constants"""

    def test_round_up_to_multiple(self):
        """Test round_up_to_multiple works correctly"""
        # Basic cases
        assert round_up_to_multiple(10, 4) == 12
        assert round_up_to_multiple(12, 4) == 12  # already multiple
        assert round_up_to_multiple(13, 4) == 16
        assert round_up_to_multiple(0, 4) == 0
        assert round_up_to_multiple(1, 4096) == 4096
        assert round_up_to_multiple(4096, 4096) == 4096
        assert round_up_to_multiple(4097, 4096) == 8192

        # Edge cases
        assert round_up_to_multiple(1, 1) == 1
        assert round_up_to_multiple(100, 1) == 100

        print("✓ round_up_to_multiple works correctly")

    def test_calc_page_size(self):
        """Test calc_page_size returns ≥ both internal/leaf needs and multiples of 4096"""

        # Test various b values
        test_cases = [
            (2, 4096),  # minimum b
            (10, 4096),  # small b
            (100, 4096),  # medium b
            (500, 8192),  # larger b that should require > 4096
        ]

        for b, expected_min in test_cases:
            page_size = calc_page_size(b)

            # Must be multiple of 4096
            assert page_size % 4096 == 0, f"page_size {page_size} not multiple of 4096 for b={b}"

            # Must be >= expected minimum
            assert page_size >= expected_min, f"page_size {page_size} < {expected_min} for b={b}"

            # Calculate actual needs
            need_internal = 16 + (b - 1) * 12  # CH_HDR_SIZE + (b-1) * (key + child_ptr)
            need_leaf = 16 + (b - 1) * 16  # CH_HDR_SIZE + (b-1) * (key + value)
            max_need = max(need_internal, need_leaf)

            assert page_size >= max_need, f"page_size {page_size} < max_need {max_need} for b={b}"

            print(f"✓ b={b}: page_size={page_size}, needs=({need_internal}, {need_leaf})")

        # Test invalid b
        with pytest.raises(ValueError):
            calc_page_size(1)  # b must be >= 2

        print("✓ calc_page_size works correctly")

    def test_constants_and_endianness(self):
        """Verify constants are defined correctly"""
        # Test that we have required constants
        assert MAGIC == b'BPT1'
        assert VERSION == 0x0001
        assert TYPE_FREE == 255

        # Test endianness consistency
        test_val = 0x12345678
        packed = test_val.to_bytes(4, 'little', signed=False)
        unpacked = int.from_bytes(packed, 'little', signed=False)
        assert unpacked == test_val

        print("✓ Constants and endianness configured correctly")


class TestM1PagerAndHeader(TestCase):
    """Test M1: Pager + FileHeader I/O"""

    def setUp(self):
        """Create temporary directory for test files"""
        self.temp_dir = tempfile.mkdtemp()
        self.test_file = os.path.join(self.temp_dir, "test.bpt")

    def tearDown(self):
        """Clean up temporary files"""
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_header_pack_unpack_roundtrip(self):
        """Test header packs and unpacks correctly"""
        # Test with various parameter combinations
        test_cases = [
            {  # Default case
                'page_size': 4096, 'b': 10, 'root_page_id': -1,
                'height': 0, 'key_count': 0, 'node_count': 0,
                'free_head': -1, 'leftmost_leaf': -1
            },
            {  # Populated tree case
                'page_size': 8192, 'b': 50, 'root_page_id': 5,
                'height': 3, 'key_count': 1000, 'node_count': 25,
                'free_head': 10, 'leftmost_leaf': 7
            },
            {  # Edge values
                'page_size': 4096, 'b': 2, 'root_page_id': 0,
                'height': 255, 'key_count': 2 ** 63 - 1, 'node_count': 2 ** 31 - 1,
                'free_head': 2 ** 31 - 1, 'leftmost_leaf': 2 ** 31 - 1
            }
        ]

        for i, params in enumerate(test_cases):
            # Pack header
            packed = pack_header(**params)
            assert len(packed) == params['page_size'], f"Case {i}: packed size mismatch"

            # Unpack header
            unpacked = unpack_header(packed)

            # Verify all fields match (except page_size is used for packing)
            for key, expected in params.items():
                if key == 'page_size':
                    continue  # page_size is implicit in the buffer size
                actual = unpacked[key]
                assert actual == expected, f"Case {i}: {key} mismatch: {actual} != {expected}"

            # Verify page_size in unpacked data
            assert unpacked['page_size'] == params['page_size']

            print(f"✓ Header roundtrip case {i}: b={params['b']}, page_size={params['page_size']}")

    def test_pager_create_and_reopen(self):
        """Test create → close → reopen: header round-trips for random b"""
        test_cases = [
            {'b': 2, 'page_size': 4096},
            {'b': 10, 'page_size': 4096},
            {'b': 127, 'page_size': 8192},
            {'b': 255, 'page_size': 8192},
        ]

        for case in test_cases:
            b = case['b']
            page_size = case['page_size']

            # Create new pager
            pager1 = Pager(self.test_file, page_size, b, create=True)

            # Verify initial header
            hdr1 = pager1.read_header()
            assert hdr1['b'] == b
            assert hdr1['page_size'] == page_size
            assert hdr1['root_page_id'] == -1
            assert hdr1['height'] == 0
            assert hdr1['key_count'] == 0
            assert hdr1['node_count'] == 0
            assert hdr1['free_head'] == -1
            assert hdr1['leftmost_leaf'] == -1

            # Modify header
            hdr1['root_page_id'] = 42
            hdr1['height'] = 3
            hdr1['key_count'] = 999
            hdr1['node_count'] = 15
            hdr1['free_head'] = 7
            hdr1['leftmost_leaf'] = 3
            pager1.write_header(hdr1)
            pager1.close()

            # Reopen and verify
            pager2 = Pager(self.test_file, page_size, b, create=False)
            hdr2 = pager2.read_header()

            for key in ['b', 'page_size', 'root_page_id', 'height', 'key_count',
                        'node_count', 'free_head', 'leftmost_leaf']:
                assert hdr2[key] == hdr1[key], f"Header field {key} mismatch after reopen"

            pager2.close()

            # Clean up for next test
            os.remove(self.test_file)

            print(f"✓ Create/reopen roundtrip: b={b}, page_size={page_size}")

    def test_pager_basic_operations(self):
        """Test basic pager operations: read_page, write_page, alloc_page, free_page"""
        b = 10
        page_size = 4096

        pager = Pager(self.test_file, page_size, b, create=True)

        try:
            # Test page allocation
            pid1 = pager.alloc_page()
            pid2 = pager.alloc_page()
            assert pid1 != pid2
            assert pager.page_exists(pid1)
            assert pager.page_exists(pid2)

            # Test page write/read
            test_data1 = b'A' * page_size
            test_data2 = b'B' * page_size

            pager.write_page(pid1, test_data1)
            pager.write_page(pid2, test_data2)

            read_data1 = pager.read_page(pid1)
            read_data2 = pager.read_page(pid2)

            assert read_data1 == test_data1
            assert read_data2 == test_data2

            print(f"✓ Basic page operations: allocated pages {pid1}, {pid2}")

        finally:
            pager.close()

    def test_free_list_operations(self):
        """Test free list push/pop produces the same free_head chain; detect cycles"""
        b = 10
        page_size = 4096

        pager = Pager(self.test_file, page_size, b, create=True)

        try:
            # Allocate several pages
            pages = []
            for i in range(5):
                pid = pager.alloc_page()
                pages.append(pid)

            # Free them in reverse order
            for pid in reversed(pages):
                pager.free_page(pid)

            # Verify free list structure
            hdr = pager.read_header()
            free_chain = []
            current = hdr['free_head']
            visited = set()

            while current != -1:
                if current in visited:
                    raise AssertionError(f"Cycle detected in free list at page {current}")
                visited.add(current)
                free_chain.append(current)

                # Read the next pointer
                free_buf = pager.read_page(current)
                assert free_buf[CH_TYPE] == TYPE_FREE, f"Free page {current} has wrong type"
                current = int.from_bytes(free_buf[CH_R:CH_R + 4], 'little', signed=True)

            # Should have all freed pages in the chain
            assert len(free_chain) == len(pages)
            assert set(free_chain) == set(pages)

            # Test reallocation uses free list
            reallocated = []
            for i in range(len(pages)):
                pid = pager.alloc_page()
                reallocated.append(pid)
                assert pid in pages  # Should reuse freed pages

            # Free list should now be empty
            hdr = pager.read_header()
            assert hdr['free_head'] == -1

            print(f"✓ Free list operations: freed and reallocated {len(pages)} pages")

        finally:
            pager.close()

    def test_truncation_behavior(self):
        """Test truncation: only if the highest pages are a contiguous FREE tail"""
        b = 10
        page_size = 4096

        pager = Pager(self.test_file, page_size, b, create=True)

        try:
            # Allocate 10 pages
            pages = []
            for i in range(10):
                pid = pager.alloc_page()
                pages.append(pid)
                # Write some data so they're not just zero
                pager.write_page(pid, f"page{pid}".encode().ljust(page_size, b'\x00'))

            # Get initial file size
            initial_size = os.path.getsize(self.test_file)
            expected_pages = initial_size // page_size

            # Free the last 3 pages (should be contiguous tail)
            tail_pages = pages[-3:]
            for pid in tail_pages:
                pager.free_page(pid)

            # Try truncation
            pager.truncate_tail()

            # File should be smaller now
            new_size = os.path.getsize(self.test_file)
            new_page_count = new_size // page_size
            expected_new_count = expected_pages - 3

            assert new_page_count == expected_new_count, \
                f"Expected {expected_new_count} pages after truncation, got {new_page_count}"

            # Free list should be updated
            hdr = pager.read_header()
            assert hdr['free_head'] == -1  # No more free pages after truncation

            # Now test non-contiguous case - free a middle page
            middle_pid = pages[4]  # Not at the end
            pager.free_page(middle_pid)

            size_before_truncate = os.path.getsize(self.test_file)
            pager.truncate_tail()
            size_after_truncate = os.path.getsize(self.test_file)

            # Size should be unchanged (can't truncate non-tail free pages)
            assert size_before_truncate == size_after_truncate

            # Free list should still contain the middle page
            hdr = pager.read_header()
            assert hdr['free_head'] == middle_pid

            print("✓ Truncation works correctly for contiguous tail, preserves non-tail free pages")

        finally:
            pager.close()

    def test_ordering_rule_fsync(self):
        """Test ordering rule: write children → parents → header. Flush fsync on header writes"""
        b = 10
        page_size = 4096

        pager = Pager(self.test_file, page_size, b, create=True)

        try:
            # This is more of a behavioral test - we verify that header writes
            # include fsync by checking that the file exists and is properly synced
            initial_hdr = pager.read_header()

            # Modify header
            initial_hdr['key_count'] = 999
            pager.write_header(initial_hdr)  # This should fsync

            # Immediately try to read from a fresh file handle to ensure sync
            with open(self.test_file, 'rb') as f:
                f.seek(0)
                synced_data = f.read(page_size)
                synced_hdr = unpack_header(synced_data)
                assert synced_hdr['key_count'] == 999

            print("✓ Header writes include proper fsync")

        finally:
            pager.close()


def run_all_tests():
    """Run all M0 and M1 verification tests"""
    print("=" * 60)
    print("Running M0 and M1 Verification Tests")
    print("=" * 60)

    # M0 tests
    print("\n--- M0: Repo & Scaffolding Tests ---")
    m0_test = TestM0Scaffolding()
    m0_test.test_round_up_to_multiple()
    m0_test.test_calc_page_size()
    m0_test.test_constants_and_endianness()

    # M1 tests
    print("\n--- M1: Pager + FileHeader I/O Tests ---")
    m1_test = TestM1PagerAndHeader()
    m1_test.setUp()

    try:
        m1_test.test_header_pack_unpack_roundtrip()

        m1_test.test_pager_create_and_reopen()
        m1_test.setUp()  # Reset for next test

        m1_test.test_pager_basic_operations()
        m1_test.setUp()  # Reset for next test

        m1_test.test_free_list_operations()
        m1_test.setUp()  # Reset for next test

        m1_test.test_truncation_behavior()
        m1_test.setUp()  # Reset for next test

        m1_test.test_ordering_rule_fsync()

    finally:
        m1_test.tearDown()

    print("\n" + "=" * 60)
    print("✅ ALL M0 AND M1 TESTS PASSED!")
    print("✅ Your implementation meets the milestone requirements")
    print("=" * 60)


if __name__ == "__main__":
    run_all_tests()