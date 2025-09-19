import os
from typing import Iterator

# Get the project root directory (where cli.py is located)
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def iter_insert_records(file_name: str) -> Iterator[tuple[int, int]]:
    """
    Read key-value pairs from CSV file in project root directory.

    Args:
        file_name: Name of the CSV file (will look in project root)

    Yields:
        Tuple of (key, value) as integers
    """
    # Force to look in project root
    file_path = os.path.join(PROJECT_ROOT, file_name)

    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File '{file_name}' not found in project root: {PROJECT_ROOT}")

    with open(file_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.split(",")
            if len(parts) != 2:
                continue
            try:
                k, v = parts
                yield int(k.strip()), int(v.strip())
            except ValueError:
                continue


def iter_delete_keys(file_name: str) -> Iterator[int]:
    """
    Read keys from CSV file in project root directory.

    Args:
        file_name: Name of the CSV file (will look in project root)

    Yields:
        Keys as integers
    """
    # Force to look in project root
    file_path = os.path.join(PROJECT_ROOT, file_name)

    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File '{file_name}' not found in project root: {PROJECT_ROOT}")

    with open(file_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield int(line)
            except ValueError:
                continue