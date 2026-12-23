"""
Checks that this version can upgrade a `state.db` created by an earlier release.

Creates a database with the release's own code, puts a row in every table, opens it with the
current code, and confirms that no data was lost and every model still loads.

Usage: uv run python scripts/check_upgrade.py [git tag ...]   (default: the newest release tag)
"""

import io
import json
import os
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# Runs against the old release's code, so it can only rely on what every release has had.
SEED = """
import datetime, enum, sys
from pathlib import Path
from sqlalchemy import insert
from immich_dog_tagger.database import create_database
from immich_dog_tagger.models import Base

def value(column):
    if column.primary_key or column.foreign_keys:
        return 1
    if getattr(column.type, "enum_class", None):
        return list(column.type.enum_class)[0]
    try:
        kind = column.type.python_type
    except NotImplementedError:
        return None
    return {
        bool: True, int: 1, float: 0.5, bytes: b"\\0" * 4, str: "x", dict: [], list: [],
        datetime.datetime: datetime.datetime(2026, 1, 1), datetime.date: datetime.date(2026, 1, 1),
    }.get(kind)

engine = create_database(Path(sys.argv[1]))
with engine.begin() as connection:
    for table in Base.metadata.sorted_tables:
        connection.execute(insert(table).values({c.name: value(c) for c in table.columns}))
"""


def run_git(*args: str) -> bytes:
    return subprocess.run(
        ["git", *args], cwd=REPO, check=True, capture_output=True
    ).stdout


def newest_release() -> str:
    tags = run_git("tag", "--merged", "HEAD", "--list", "v*", "--sort=-v:refname")
    if not tags:
        sys.exit("error: no release tags found. Fetch them with: git fetch --tags")
    return tags.decode().split()[0]


def read_rows(database: Path) -> dict[str, list[dict]]:
    connection = sqlite3.connect(database)
    connection.row_factory = sqlite3.Row
    try:
        tables = [
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        ]
        return {
            table: [dict(row) for row in connection.execute(f'SELECT * FROM "{table}"')]
            for table in tables
        }
    finally:
        connection.close()


def check(tag: str) -> None:
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from immich_dog_tagger.database import create_database
    from immich_dog_tagger.models import Base

    with tempfile.TemporaryDirectory() as temp:
        source, state = Path(temp, "source"), Path(temp, "state")

        with tarfile.open(fileobj=io.BytesIO(run_git("archive", tag, "src"))) as tar:
            tar.extractall(source, filter="data")

        subprocess.run(
            [sys.executable, "-c", SEED, str(state)],
            check=True,
            env={**os.environ, "PYTHONPATH": str(source / "src")},
        )

        before = read_rows(state / "state.db")
        engine = create_database(state)
        after = read_rows(state / "state.db")

        for table, rows in before.items():
            kept = [
                {column: row.get(column) for column in rows[0]} for row in after[table]
            ]
            if rows and kept != rows:
                sys.exit(
                    f"error: upgrading from {tag} changed {table}:\n"
                    f"  before: {json.dumps(rows, default=str)}\n"
                    f"  after:  {json.dumps(kept, default=str)}"
                )

        with Session(engine) as session:
            for mapper in Base.registry.mappers:
                session.scalars(select(mapper.class_)).all()

        engine.dispose()

    print(f"OK: upgraded a {tag} database ({len(before)} tables)")


if __name__ == "__main__":
    for release in sys.argv[1:] or [newest_release()]:
        check(release)
