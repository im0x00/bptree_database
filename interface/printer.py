from typing import Optional

def print_search_path(level_keys: list[list[int]]) -> None:
    for level, keys in enumerate(level_keys):
        print(f"level {level}: {' '.join(map(str, keys))}")

def print_search_result(value: Optional[int]) -> None:
    if value is None:
        print("NOT FOUND")
    else:
        print(value)

def print_range_pair(k: int, v: int) -> None:
    print(f"{k},{v}")