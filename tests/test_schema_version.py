import hashlib
import sqlite3
from contextlib import closing

import pytest

from immich_dog_tagger import cli
from immich_dog_tagger.database import (
    SCHEMA_VERSION,
    SchemaTooNewError,
    create_database,
)
from immich_dog_tagger.models import Base
from immich_dog_tagger.services.backup import (
    PRE_UPGRADE_BACKUPS_KEPT,
    BackupError,
    BackupService,
)

# When this fails, models.py changed the schema: add a migration for existing databases, increase
# SCHEMA_VERSION in database.py, and update both values here.
EXPECTED_SCHEMA = (1, "76d16c610e82996d")


def schema_fingerprint() -> str:
    columns = sorted(
        f"{table.name}.{column.name} {column.type} {column.nullable}"
        for table in Base.metadata.tables.values()
        for column in table.columns
    )
    return hashlib.sha256("\n".join(columns).encode()).hexdigest()[:16]


def user_version(state_dir) -> int:
    with closing(sqlite3.connect(state_dir / "state.db")) as connection:
        return connection.execute("PRAGMA user_version").fetchone()[0]


def set_user_version(state_dir, version: int) -> None:
    with closing(sqlite3.connect(state_dir / "state.db")) as connection:
        connection.execute(f"PRAGMA user_version = {version}")


def pre_upgrade_backups(state_dir):
    return sorted((state_dir / "backups").glob("pre-upgrade-*.db"))


def test_schema_version_is_increased_when_the_schema_changes():
    assert (SCHEMA_VERSION, schema_fingerprint()) == EXPECTED_SCHEMA


def test_new_database_is_stamped_without_a_backup(tmp_path):
    create_database(tmp_path).dispose()

    assert user_version(tmp_path) == SCHEMA_VERSION
    assert pre_upgrade_backups(tmp_path) == []


def test_reopening_a_current_database_makes_no_backup(tmp_path):
    create_database(tmp_path).dispose()
    create_database(tmp_path).dispose()

    assert pre_upgrade_backups(tmp_path) == []


def test_older_database_is_backed_up_before_it_is_upgraded(tmp_path):
    create_database(tmp_path).dispose()
    set_user_version(tmp_path, 0)

    create_database(tmp_path).dispose()

    (backup,) = pre_upgrade_backups(tmp_path)
    with closing(sqlite3.connect(backup)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 0
    assert user_version(tmp_path) == SCHEMA_VERSION


def test_upgrade_stops_when_the_backup_fails(tmp_path, monkeypatch):
    create_database(tmp_path).dispose()
    set_user_version(tmp_path, 0)

    def fail(self):
        raise BackupError("disk full")

    monkeypatch.setattr(BackupService, "create_pre_upgrade_backup", fail)

    with pytest.raises(BackupError):
        create_database(tmp_path)

    assert user_version(tmp_path) == 0


def test_database_from_a_newer_release_is_refused_and_unchanged(tmp_path):
    create_database(tmp_path).dispose()
    set_user_version(tmp_path, SCHEMA_VERSION + 1)
    before = (tmp_path / "state.db").read_bytes()

    with pytest.raises(SchemaTooNewError, match="newer release"):
        create_database(tmp_path)

    assert (tmp_path / "state.db").read_bytes() == before


def test_cli_reports_a_newer_database_without_a_traceback(
    tmp_path, monkeypatch, capsys
):
    create_database(tmp_path).dispose()
    set_user_version(tmp_path, SCHEMA_VERSION + 1)
    monkeypatch.setenv("STATE_DIR", str(tmp_path))
    monkeypatch.setattr("sys.argv", ["immich-dog-tagger", "init-db"])

    with pytest.raises(SystemExit) as exit_info:
        cli.main()

    assert exit_info.value.code == 1
    assert "Can't open the database" in capsys.readouterr().out


def test_only_the_newest_pre_upgrade_backups_are_kept(tmp_path):
    create_database(tmp_path).dispose()
    service = BackupService(tmp_path)
    manual = service.create_backup()
    for day in range(1, PRE_UPGRADE_BACKUPS_KEPT + 2):
        (service.backup_dir / f"pre-upgrade-2020010{day}T000000Z.db").touch()

    newest = service.create_pre_upgrade_backup()

    kept = pre_upgrade_backups(tmp_path)
    assert len(kept) == PRE_UPGRADE_BACKUPS_KEPT
    assert kept[-1] == newest.path
    assert manual.path.exists()
