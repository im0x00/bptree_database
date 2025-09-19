from tree.bplustree import BPlusTree
from interface.printer import print_search_result, print_search_path, print_range_pair
from data_io.csv_io import iter_insert_records, iter_delete_keys


def run_command(args) -> int:
    t = BPlusTree()
    try:
        # Handle create command
        if args.create:
            indexfile, b = args.create
            t.create(indexfile, int(b))
            return 0

        # Handle search command
        if args.search:
            indexfile, key = args.search
            t.open(indexfile)
            val, path = t.search(int(key))
            print_search_path(path)
            print_search_result(val)
            return 0

        # Handle range search command
        if args.range:
            indexfile, start_key, end_key = args.range
            t.open(indexfile)

            # Convert generator to list to check if empty
            results = list(t.range(int(start_key), int(end_key)))

            # Print all results (or nothing if empty)
            for k, v in results:
                print_range_pair(k, v)

            return 0

        # Handle insert command
        if args.insert:
            indexfile, datafile = args.insert
            t.open(indexfile)

            for k, v in iter_insert_records(datafile):
                try:
                    t.insert(k, v)
                except Exception:
                    pass
            return 0

        # Handle delete command
        if args.delete:
            indexfile, datafile = args.delete
            t.open(indexfile)
            for k in iter_delete_keys(datafile):
                try:
                    t.delete(k)
                except Exception:
                    # Errors ignored per spec
                    pass
            return 0

        return 2
    finally:
        t.close()