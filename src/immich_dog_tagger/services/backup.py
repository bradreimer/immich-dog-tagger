"""SQLite-aware backup service for state.db."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

#: How many automatic pre-upgrade backups to keep.
PRE_UPGRADE_BACKUPS_KEPT = 3

#: SQLite finds these by name. The write-ahead log can hold committed changes that aren't in
#: the main file yet, for example after the container was killed.
_COMPANION_SUFFIXES = ("-wal", "-shm")


@dataclass(frozen=True)
class BackupResult:
    path: Path
    created_at: datetime
    size_bytes: int


class BackupError(Exception):
    pass


class BackupService:
    def __init__(self, state_dir: Path) -> None:
        self.db_path = state_dir / "state.db"
        self.backup_dir = state_dir / "backups"

    def create_pre_upgrade_backup(self) -> BackupResult:
        """
        Back up before a schema upgrade, keeping the newest few of these. Backups an operator
        made are named differently and are never pruned.
        """
        result = self.create_backup(prefix="pre-upgrade")

        backups = sorted(self.backup_dir.glob("pre-upgrade-*.db"))
        for old in backups[:-PRE_UPGRADE_BACKUPS_KEPT]:
            old.unlink(missing_ok=True)

        return result

    def create_backup(self, *, prefix: str = "state") -> BackupResult:
        if not self.db_path.exists():
            raise BackupError(f"Source database not found: {self.db_path}")

        self.backup_dir.mkdir(parents=True, exist_ok=True)

        ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        dest = self.backup_dir / f"{prefix}-{ts}.db"

        if dest.exists():
            raise BackupError(f"Backup already exists: {dest}")

        try:
            src = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True)
            dst = sqlite3.connect(str(dest))
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
        except sqlite3.Error as exc:
            dest.unlink(missing_ok=True)
            raise BackupError(f"Backup failed: {exc}") from exc

        created_at = datetime.now(UTC)
        return BackupResult(
            path=dest, created_at=created_at, size_bytes=dest.stat().st_size
        )

    def validate_backup(self, path: Path) -> None:
        """Raise BackupError if the file is not a valid, readable SQLite database."""
        if not path.exists():
            raise BackupError(f"Backup file not found: {path}")
        try:
            conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            try:
                result = conn.execute("PRAGMA integrity_check").fetchone()
                if result[0] != "ok":
                    raise BackupError(f"Integrity check failed: {result[0]}")
            finally:
                conn.close()
        except sqlite3.Error as exc:
            raise BackupError(f"Cannot open backup as SQLite: {exc}") from exc

    def list_backups(self) -> list[BackupResult]:
        if not self.backup_dir.exists():
            return []
        results = []
        for p in sorted(self.backup_dir.glob("state-*.db")):
            stat = p.stat()
            results.append(
                BackupResult(
                    path=p,
                    created_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC),
                    size_bytes=stat.st_size,
                )
            )
        return results

    def restore_backup(
        self, backup_path: Path, *, allow_overwrite: bool = False
    ) -> Path:
        """Replace state.db with backup_path. Returns the rollback copy path."""
        self.validate_backup(backup_path)

        rollback: Path | None = None
        if self.db_path.exists():
            ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            rollback = self.backup_dir / f"rollback-{ts}.db"
            if rollback.exists() and not allow_overwrite:
                raise BackupError(f"Rollback path already exists: {rollback}")
            _move_database(self.db_path, rollback)

        try:
            src = sqlite3.connect(f"file:{backup_path}?mode=ro", uri=True)
            dst = sqlite3.connect(str(self.db_path))
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
        except sqlite3.Error as exc:
            # Roll forward: put the original back
            if rollback and rollback.exists():
                _move_database(rollback, self.db_path)
            raise BackupError(f"Restore failed: {exc}") from exc

        return rollback or self.db_path


def _move_database(source: Path, destination: Path) -> None:
    """
    Move a SQLite file together with its write-ahead log, so the moved copy is complete and no
    stale log is left behind for the file that replaces it.
    """
    source.rename(destination)

    for suffix in _COMPANION_SUFFIXES:
        companion = source.with_name(source.name + suffix)
        target = destination.with_name(destination.name + suffix)

        if companion.exists():
            companion.rename(target)
        else:
            target.unlink(missing_ok=True)
