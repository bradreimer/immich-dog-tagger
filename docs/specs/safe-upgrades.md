# Safe upgrades and rollback

Tracking issue: [#443](https://github.com/bradreimer/immich-dog-tagger/issues/443).

## Purpose

Protect `state.db` during upgrades. It holds review history and learned examples that can't be
regenerated, and its schema is upgraded automatically on startup.

## User story

As an operator, I want an upgrade to protect my review history without my having to plan for it,
so that I can go back to the previous release if something goes wrong.

## Goals

- There's always a copy of the database from just before a schema upgrade.
- An older release can't damage a database that a newer one has upgraded.
- Every release is known to upgrade databases created by the one before it.

## Non-goals

- Down-migrations. Rolling back means restoring the backup.
- Replacing the additive migrations in `database.py` with a migration framework.
- Backing up photos or crops, which can be rebuilt from Immich.

## Requirements

- `state.db` records its schema version in SQLite's `user_version`. Databases from before this
  existed count as version 0.
- Before upgrading an older database, the app writes `backups/pre-upgrade-<time>.db`. If that
  fails, for example because the disk is full, the app stops without changing the database.
- The newest three pre-upgrade backups are kept. Backups that an operator made are never deleted.
- A database with a newer schema version is refused, unchanged, with a message that says what to
  do. This applies to the server and the CLI.
- The version is recorded after every migration finishes, so an interrupted upgrade is retried.
- Restoring a backup keeps a complete copy of the replaced database, including changes that are
  still in SQLite's write-ahead log.
- A test fails when the schema changes without a new schema version.
- CI upgrades a database created by the newest release and checks that no rows are lost.

## Acceptance criteria

- Given a database from an earlier release, starting this one creates a backup, and then upgrades.
- Given a database that's already current, starting creates no backup.
- Given a database from a newer release, starting fails and the file doesn't change.
- Given a failed backup, starting fails and the schema version doesn't change.

## Open questions

- Releases before 1.58.0 don't check the schema version, so they open a newer database without a
  warning. Restore the backup before you go back to one of them.
