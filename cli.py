from __future__ import annotations
import argparse
from interface.controller import run_command


def parse_args(argv=None):
    p = argparse.ArgumentParser(prog="bptree")

    # Create mutually exclusive group for commands
    group = p.add_mutually_exclusive_group(required=True)

    # Create command: bptree -c indexfile b
    group.add_argument('-c', '--create', nargs=2, metavar=('indexfile', 'b'),
                       help='Create new index file with specified node size')

    # Insert command: bptree -i indexfile datafile
    group.add_argument('-i', '--insert', nargs=2, metavar=('indexfile', 'datafile'),
                       help='Insert key-value pairs from data file')

    # Delete command: bptree -d indexfile datafile
    group.add_argument('-d', '--delete', nargs=2, metavar=('indexfile', 'datafile'),
                       help='Delete keys from data file')

    # Single search command: bptree -s indexfile key
    group.add_argument('-s', '--search', nargs=2, metavar=('indexfile', 'key'),
                       help='Search for single key')

    # Range search command: bptree -r indexfile start_key end_key
    group.add_argument('-r', '--range', nargs=3, metavar=('indexfile', 'start_key', 'end_key'),
                       help='Range search between start_key and end_key')

    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    return run_command(args)


if __name__ == "__main__":
    raise SystemExit(main())