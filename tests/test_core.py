# tests/test_core.py
import subprocess
import sys
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # project root where cli.py lives
PY = sys.executable
CLI = str(ROOT / "cli.py")


def run_cli(args, cwd=ROOT):
    cmd = [PY, CLI] + list(args)
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)


def cleanup_files(*paths):
    for p in paths:
        try:
            Path(p).unlink()
        except Exception:
            pass


def test_create_and_search_empty(tmp_path):
    idx = tmp_path / "test_empty.dat"

    # create index
    r = run_cli(["-c", str(idx), "4"])
    assert r.returncode == 0, f"create failed: {r.stderr}"

    # search empty -> NOT FOUND
    r = run_cli(["-s", str(idx), "10"])
    assert r.returncode == 0, f"search failed: {r.stderr}"
    assert "NOT FOUND" in r.stdout


def test_insert_range_delete_persistence(tmp_path):
    idx = tmp_path / "test_persist.dat"

    # prepare CSVs in tmp and copy to project root because csv_io looks in project root
    insert_name = "test_values.csv"
    delete_name = "delete_values.csv"
    tmp_insert = tmp_path / insert_name
    tmp_delete = tmp_path / delete_name

    tmp_insert.write_text(
        "\n".join(["10,100", "20,200", "30,300", "5,50", "15,150", "25,250"]),
        encoding="utf-8",
    )
    tmp_delete.write_text("\n".join(["10", "20"]), encoding="utf-8")

    root_insert = ROOT / insert_name
    root_delete = ROOT / delete_name

    # ensure no stale files
    cleanup_files(root_insert, root_delete, idx)

    shutil.copyfile(tmp_insert, root_insert)
    shutil.copyfile(tmp_delete, root_delete)

    try:
        # create index
        r = run_cli(["-c", str(idx), "4"])
        assert r.returncode == 0, f"create failed: {r.stderr}"

        # insert (datafile name is basename; csv_io will look in project root)
        r = run_cli(["-i", str(idx), insert_name])
        assert r.returncode == 0, f"insert failed: {r.stderr}"

        # search existing
        r = run_cli(["-s", str(idx), "20"])
        assert r.returncode == 0
        assert "200" in r.stdout

        # search non-existing
        r = run_cli(["-s", str(idx), "22"])
        assert r.returncode == 0
        assert "NOT FOUND" in r.stdout

        # range query [10,25]
        r = run_cli(["-r", str(idx), "10", "25"])
        out = r.stdout
        assert "10,100" in out and "15,150" in out and "20,200" in out and "25,250" in out

        # delete keys
        r = run_cli(["-d", str(idx), delete_name])
        assert r.returncode == 0

        # deleted key -> NOT FOUND
        r = run_cli(["-s", str(idx), "10"])
        assert r.returncode == 0
        assert "NOT FOUND" in r.stdout

        # remaining key still present
        r = run_cli(["-s", str(idx), "30"])
        assert r.returncode == 0
        assert "300" in r.stdout

        # persistence: reopen and search
        r = run_cli(["-s", str(idx), "30"])
        assert r.returncode == 0
        assert "300" in r.stdout

    finally:
        # cleanup copied CSVs and index file
        cleanup_files(root_insert, root_delete, idx)