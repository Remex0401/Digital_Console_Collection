"""Create consistent SQLite snapshots for the HTTP export and scheduled backups."""

import os
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path


def snapshot(source: Path, destination: Path) -> None:
    """Open the source read-only so a typo cannot create an empty collection."""
    uri = source.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as live, closing(sqlite3.connect(destination)) as copy:
        live.execute("SELECT id FROM collection LIMIT 1")
        live.backup(copy)
        if copy.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise RuntimeError("SQLite snapshot failed its integrity check")
        if copy.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("SQLite snapshot has broken references")


def main() -> None:
    if sys.stdout.isatty():
        raise SystemExit("Pipe this command into an encryption tool.")
    source = Path(os.environ.get("DATA_DIR", "data")) / "gamevault.sqlite3"
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "snapshot.sqlite3"
        snapshot(source, path)
        with path.open("rb") as stream:
            shutil.copyfileobj(stream, sys.stdout.buffer)


if __name__ == "__main__":
    main()
