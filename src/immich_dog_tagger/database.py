"""
Database initialization and access.
"""

import logging
import sqlite3
from pathlib import Path

from sqlalchemy import create_engine, event, inspect

from .embedder import LEGACY_OPENCLIP_MODEL_ID
from .models import Base
from .services.backup import BackupService

logger = logging.getLogger(__name__)

#: Version of the `state.db` layout, stored in SQLite's `user_version`. Increase it whenever
#: `models.py` changes the schema or a migration below changes stored data, so existing
#: databases are backed up before they're upgraded and older releases refuse to open them.
#: `tests/test_schema_version.py` fails if the schema changes and this doesn't.
SCHEMA_VERSION = 1


class SchemaTooNewError(Exception):
    """
    `state.db` was last opened by a newer release, whose data this one may misread or damage.
    """


def _prepare_for_upgrade(state_dir: Path) -> None:
    """
    Check an existing `state.db` before anything writes to it.

    Raises :class:`SchemaTooNewError` if a newer release created it. If this release is about to
    upgrade it, backs it up first; a failed backup propagates and stops the upgrade, because
    migrations have no way back other than that copy.
    """
    database_path = state_dir / "state.db"

    if not database_path.exists() or database_path.stat().st_size == 0:
        return

    connection = sqlite3.connect(database_path, timeout=30)
    try:
        found = connection.execute("PRAGMA user_version").fetchone()[0]
        has_tables = connection.execute(
            "SELECT EXISTS (SELECT 1 FROM sqlite_master WHERE type = 'table')"
        ).fetchone()[0]
    finally:
        connection.close()

    if found > SCHEMA_VERSION:
        raise SchemaTooNewError(
            f"{database_path} uses schema version {found}, but this release only supports up to "
            f"{SCHEMA_VERSION}. Run the newer release again, or restore a backup made before "
            'the upgrade. See "Rolling back" in docs/deployment.md.'
        )

    if found < SCHEMA_VERSION and has_tables:
        backup = BackupService(state_dir).create_pre_upgrade_backup()
        logger.info(
            "Upgrading state.db from schema version %d to %d. Backup: %s",
            found,
            SCHEMA_VERSION,
            backup.path,
        )


def create_database(state_dir: Path):
    """
    Create or open the application database, upgrading its schema if needed.
    """

    state_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    _prepare_for_upgrade(state_dir)

    database_path = state_dir / "state.db"

    engine = create_engine(
        f"sqlite:///{database_path}",
        # A write transaction (a pipeline job committing a batch, a review
        # action) briefly holds SQLite's single write lock. Without a
        # busy_timeout, any other connection that lands on that window fails
        # immediately with "database is locked" instead of waiting the
        # moment it takes for the lock to clear (issue #104).
        connect_args={"timeout": 30},
        # Opening the Library tab for a dog with many pending photos can fire
        # dozens of near-simultaneous GET /crops/{id} thumbnail requests. The
        # previous default pool (size 5 + overflow 10 == 15 connections) fills
        # up under that burst, and the default 30s pool_timeout meant every
        # other crop request in the app -- unrelated dogs, the review
        # workspace -- blocked for up to 30s before failing (issue #164). A
        # bigger pool absorbs a larger burst, and a short pool_timeout makes
        # an actual overflow fail fast instead of stalling everything else.
        pool_size=20,
        max_overflow=20,
        pool_timeout=5,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, connection_record) -> None:
        # Default rollback-journal mode lets a plain SELECT's implicit read
        # transaction hold a SHARED lock for as long as it stays open --
        # which, across a batch of slow per-item pipeline work (downloads,
        # embedding), can outlast the busy_timeout above and still surface
        # as "database is locked" for an unrelated writer (issue #107). WAL
        # mode lets readers and a writer proceed concurrently, leaving only
        # writer-vs-writer contention for busy_timeout to smooth over.
        # synchronous=NORMAL is WAL's recommended companion: safe against
        # application/OS crashes, only losing durability on a power loss
        # (acceptable for a local, single-host deployment).
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()

    Base.metadata.create_all(engine)

    _ensure_identity_activation_column(engine)
    _ensure_classification_pass_columns(engine)
    _ensure_classification_pass_trend_columns(engine)
    _ensure_identity_species_column(engine)
    _ensure_crop_species_column(engine)
    _ensure_pipeline_job_visible_column(engine)
    _ensure_pipeline_job_cancel_requested_column(engine)
    _ensure_pipeline_job_heartbeat_column(engine)
    _ensure_asset_metadata_columns(engine)
    _ensure_embedding_example_location_columns(engine)
    _ensure_crop_not_animal_column(engine)
    _ensure_asset_exif_dimension_columns(engine)
    _ensure_asset_upright_detected_at_column(engine)
    _ensure_embedding_model_columns(engine)
    _ensure_account_columns(engine)
    _ensure_detection_detector_column(engine)
    _ensure_pipeline_job_target_asset_column(engine)
    _ensure_account_active_column(engine)
    _ensure_pipeline_job_full_scan_column(engine)
    _cleanup_dangling_pet_occurrences(engine)
    _disable_learn_schedules(engine)
    _record_schema_version(engine)

    return engine


def _record_schema_version(engine) -> None:
    """
    Runs last, so an interrupted upgrade is backed up and retried on the next start.
    """
    with engine.begin() as connection:
        if connection.exec_driver_sql("PRAGMA user_version").scalar() != SCHEMA_VERSION:
            connection.exec_driver_sql(f"PRAGMA user_version = {SCHEMA_VERSION}")


def _ensure_identity_activation_column(engine) -> None:
    inspector = inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("identities")}

    if "is_active" in columns:
        return

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "ALTER TABLE identities ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT 1"
        )


def _ensure_classification_pass_columns(engine) -> None:
    inspector = inspect(engine)
    columns = {
        column["name"] for column in inspector.get_columns("crop_classifications")
    }

    statements = []

    if "classifier_version" not in columns:
        statements.append(
            "ALTER TABLE crop_classifications ADD COLUMN classifier_version VARCHAR(32)"
        )

    if "classification_pass_id" not in columns:
        statements.append(
            "ALTER TABLE crop_classifications ADD COLUMN classification_pass_id INTEGER "
            "REFERENCES classification_passes(id)"
        )

    if "embedding" not in columns:
        statements.append("ALTER TABLE crop_classifications ADD COLUMN embedding BLOB")

    if not statements:
        return

    with engine.begin() as connection:
        for statement in statements:
            connection.exec_driver_sql(statement)


def _ensure_identity_species_column(engine) -> None:
    """
    DT-1110: identities gained a `species` column and their uniqueness
    changed from `name` alone to `(species, name)`, so a dog "Max" and a
    cat "Max" can coexist. SQLite cannot ALTER a table to add or change a
    UNIQUE constraint in place, so -- only for a database that predates this
    column -- rebuild the table: create the new shape, copy every existing
    row across with species='DOG' (the only species that existed before
    this ticket, so this is a behavior-preserving backfill, not a guess),
    then swap it in for the old table.

    Stored as 'DOG'/'CAT' (the enum member *name*), not 'dog'/'cat' (its
    value) -- SQLAlchemy's Enum(native_enum=False) looks columns up by
    member name, not value, when mapping a stored string back to the Python
    enum. A lowercase value here would round-trip through raw SQL fine but
    raise LookupError the moment the ORM tries to read it back.
    """
    inspector = inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("identities")}

    if "species" in columns:
        return

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE identities_new ("
            "id INTEGER NOT NULL PRIMARY KEY, "
            "species VARCHAR(8) NOT NULL DEFAULT 'DOG', "
            "name VARCHAR(64) NOT NULL, "
            "is_active BOOLEAN NOT NULL DEFAULT 1, "
            "UNIQUE (species, name)"
            ")"
        )
        connection.exec_driver_sql(
            "INSERT INTO identities_new (id, species, name, is_active) "
            "SELECT id, 'DOG', name, is_active FROM identities"
        )
        connection.exec_driver_sql("DROP TABLE identities")
        connection.exec_driver_sql("ALTER TABLE identities_new RENAME TO identities")


def _ensure_crop_species_column(engine) -> None:
    """
    DT-1110: crops gained a `species` column, set explicitly by
    DetectionService at creation time. A plain ADD COLUMN suffices here
    (unlike identities, no uniqueness constraint changes) -- and the
    DEFAULT 'DOG' is a correct backfill, not a guess: CropWriter only ever
    created a Crop for a "dog" detection before this ticket, so every
    existing crop already is one. Stored as the enum member name ('DOG'),
    not its value ('dog') -- see the identical note on
    _ensure_identity_species_column.
    """
    inspector = inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("crops")}

    if "species" in columns:
        return

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "ALTER TABLE crops ADD COLUMN species VARCHAR(8) NOT NULL DEFAULT 'DOG'"
        )


def _ensure_classification_pass_trend_columns(engine) -> None:
    inspector = inspect(engine)
    columns = {
        column["name"] for column in inspector.get_columns("classification_passes")
    }

    statements = []

    if "labeled_example_count" not in columns:
        statements.append(
            "ALTER TABLE classification_passes ADD COLUMN labeled_example_count INTEGER"
        )

    if "review_queue_size" not in columns:
        statements.append(
            "ALTER TABLE classification_passes ADD COLUMN review_queue_size INTEGER"
        )

    if not statements:
        return

    with engine.begin() as connection:
        for statement in statements:
            connection.exec_driver_sql(statement)


def _ensure_pipeline_job_visible_column(engine) -> None:
    """
    DT-1116: "Clear list" in the Job Queue UI used to only filter the
    frontend's local state, so a refresh brought every job straight back
    (github.com/bradreimer/immich-dog-tagger/issues/12). Every existing job
    defaults to visible=True on migration -- clearing is something an
    operator does going forward, not a retroactive change to what's
    currently displayed.
    """
    inspector = inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("pipeline_jobs")}

    if "visible" in columns:
        return

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "ALTER TABLE pipeline_jobs ADD COLUMN visible BOOLEAN NOT NULL DEFAULT 1"
        )


def _ensure_pipeline_job_cancel_requested_column(engine) -> None:
    """Issue #111: lets cancel_job() flag a RUNNING job for cancellation."""
    inspector = inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("pipeline_jobs")}

    if "cancel_requested" in columns:
        return

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "ALTER TABLE pipeline_jobs ADD COLUMN cancel_requested BOOLEAN NOT NULL DEFAULT 0"
        )


def _ensure_pipeline_job_heartbeat_column(engine) -> None:
    """Issue #134: liveness signal used to tell an active job from a stuck one."""
    inspector = inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("pipeline_jobs")}

    if "heartbeat_at" in columns:
        return

    # Left NULL for existing rows rather than backfilled to now(): a job
    # that was already RUNNING before this column existed falls back to
    # started_at/created_at (PipelineJob.last_activity_at), so its real age
    # is preserved instead of being reset to "just seen alive".
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "ALTER TABLE pipeline_jobs ADD COLUMN heartbeat_at DATETIME"
        )


def _ensure_asset_metadata_columns(engine) -> None:
    """
    Issue #94: assets gained cached location/people/favorite fields sourced
    from Immich's own exifInfo/people/isFavorite. Plain ADD COLUMNs suffice
    -- no uniqueness/constraint changes -- and every default is a correct
    backfill for existing rows (nothing was known before this column
    existed), not a guess.
    """
    inspector = inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("assets")}

    statements = []

    if "latitude" not in columns:
        statements.append("ALTER TABLE assets ADD COLUMN latitude FLOAT")

    if "longitude" not in columns:
        statements.append("ALTER TABLE assets ADD COLUMN longitude FLOAT")

    if "country" not in columns:
        statements.append("ALTER TABLE assets ADD COLUMN country VARCHAR(128)")

    if "state" not in columns:
        statements.append("ALTER TABLE assets ADD COLUMN state VARCHAR(128)")

    if "city" not in columns:
        statements.append("ALTER TABLE assets ADD COLUMN city VARCHAR(128)")

    if "is_favorite" not in columns:
        statements.append(
            "ALTER TABLE assets ADD COLUMN is_favorite BOOLEAN NOT NULL DEFAULT 0"
        )

    if "people" not in columns:
        statements.append(
            "ALTER TABLE assets ADD COLUMN people JSON NOT NULL DEFAULT '[]'"
        )

    if "metadata_synced_at" not in columns:
        statements.append("ALTER TABLE assets ADD COLUMN metadata_synced_at DATETIME")

    if not statements:
        return

    with engine.begin() as connection:
        for statement in statements:
            connection.exec_driver_sql(statement)


def _ensure_asset_exif_dimension_columns(engine) -> None:
    """
    Stale-detection auto-repair spec (docs/specs/stale-detection-auto-repair.md):
    assets gain cached exifImageWidth/exifImageHeight/orientation from
    Immich's own exifInfo, alongside the existing latitude/longitude fields.
    Plain ADD COLUMNs -- an existing asset's values are unknown (NULL) until
    its next scan, not guessed at.
    """
    inspector = inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("assets")}

    statements = []

    if "exif_width" not in columns:
        statements.append("ALTER TABLE assets ADD COLUMN exif_width INTEGER")

    if "exif_height" not in columns:
        statements.append("ALTER TABLE assets ADD COLUMN exif_height INTEGER")

    if "exif_orientation" not in columns:
        statements.append("ALTER TABLE assets ADD COLUMN exif_orientation INTEGER")

    if not statements:
        return

    with engine.begin() as connection:
        for statement in statements:
            connection.exec_driver_sql(statement)


def _ensure_asset_upright_detected_at_column(engine) -> None:
    """
    Issue #386: assets gain an `upright_detected_at` marker recording when
    detection last ran on the EXIF-orientation-corrected decode. Plain ADD
    COLUMN -- NULL is the correct backfill, since nothing recorded that for
    any existing asset; the stale-detection check keeps using its geometric
    test for those.
    """
    inspector = inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("assets")}

    if "upright_detected_at" in columns:
        return

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "ALTER TABLE assets ADD COLUMN upright_detected_at DATETIME"
        )


def _ensure_crop_not_animal_column(engine) -> None:
    """
    Issue #185: crops gained a `not_animal` flag so a Photo Lookup box can be
    marked as a YOLO false positive. Plain ADD COLUMN -- no constraint
    changes -- and False is a correct backfill for existing rows: nothing
    was ever marked before this column existed.
    """
    inspector = inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("crops")}

    if "not_animal" in columns:
        return

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "ALTER TABLE crops ADD COLUMN not_animal BOOLEAN NOT NULL DEFAULT 0"
        )


def _ensure_embedding_model_columns(engine) -> None:
    """
    ADR-010: every EmbeddingExample/CropClassification row written before this column existed
    was produced by the OpenCLIP embedder this project exclusively used until now, so -- unlike
    most additive columns here -- existing rows get backfilled with a known value
    (LEGACY_OPENCLIP_MODEL_ID) instead of NULL, so `reembed` (services/reembed.py) can find and
    recompute them by querying for that sentinel rather than assuming every existing row predates
    the new model.

    embedding_examples.embedding is NOT NULL, so every existing row has a real (OpenCLIP) vector
    and can take the column default directly. crop_classifications.embedding is nullable, so a
    row with no embedding yet stays NULL here too rather than claiming a model produced a vector
    that was never actually computed.
    """
    inspector = inspect(engine)

    example_columns = {
        column["name"] for column in inspector.get_columns("embedding_examples")
    }
    classification_columns = {
        column["name"] for column in inspector.get_columns("crop_classifications")
    }

    statements = []

    if "embedding_model" not in example_columns:
        statements.append(
            "ALTER TABLE embedding_examples ADD COLUMN embedding_model VARCHAR(128) "
            f"NOT NULL DEFAULT '{LEGACY_OPENCLIP_MODEL_ID}'"
        )

    backfill_classifications = False

    if "embedding_model" not in classification_columns:
        statements.append(
            "ALTER TABLE crop_classifications ADD COLUMN embedding_model VARCHAR(128)"
        )
        backfill_classifications = True

    if not statements:
        return

    with engine.begin() as connection:
        for statement in statements:
            connection.exec_driver_sql(statement)

        if backfill_classifications:
            connection.exec_driver_sql(
                "UPDATE crop_classifications SET embedding_model = "
                f"'{LEGACY_OPENCLIP_MODEL_ID}' WHERE embedding IS NOT NULL"
            )


def _ensure_embedding_example_location_columns(engine) -> None:
    """
    v1.9/ADR-007: reference examples gained a denormalized location snapshot
    (mirroring captured_at) so spatial_weight() can score a candidate without
    joining back to Asset. Additive -- existing examples get NULL, the same
    fail-open outcome as a missing captured_at, not a guessed location.
    """
    inspector = inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("embedding_examples")}

    statements = []

    if "latitude" not in columns:
        statements.append("ALTER TABLE embedding_examples ADD COLUMN latitude FLOAT")

    if "longitude" not in columns:
        statements.append("ALTER TABLE embedding_examples ADD COLUMN longitude FLOAT")

    if not statements:
        return

    with engine.begin() as connection:
        for statement in statements:
            connection.exec_driver_sql(statement)


def _ensure_account_columns(engine) -> None:
    """
    Issue #346: assets, synced_assets, pipeline_jobs, and pipeline_schedules
    each gain a nullable account_id referencing the new immich_accounts
    table. Plain ADD COLUMNs -- no existing uniqueness constraint changes
    (a deliberate scope decision, see Asset.account_id's docstring), so no
    SQLite table rebuild is needed for any of the four.

    This only adds the columns; it does not create the "default" account row
    or backfill existing Asset rows onto it -- that needs `Config.accounts`,
    which this function (called from create_database(), which only ever
    sees a state_dir) has no access to. See
    `services.accounts.AccountService.sync_from_config()`, called once at
    application/CLI startup once a `Config` is available.
    """
    inspector = inspect(engine)

    tables_and_column_types = (
        ("assets", "INTEGER REFERENCES immich_accounts(id)"),
        ("synced_assets", "INTEGER REFERENCES immich_accounts(id)"),
        ("pipeline_jobs", "INTEGER REFERENCES immich_accounts(id)"),
        ("pipeline_schedules", "INTEGER REFERENCES immich_accounts(id)"),
    )

    with engine.begin() as connection:
        for table, column_type in tables_and_column_types:
            columns = {column["name"] for column in inspector.get_columns(table)}

            if "account_id" in columns:
                continue

            connection.exec_driver_sql(
                f"ALTER TABLE {table} ADD COLUMN account_id {column_type}"
            )


def _ensure_detection_detector_column(engine) -> None:
    """
    Issue #390: detections record which detector produced them. Every row
    before this column existed came from YOLO -- the only detector there was
    -- so 'yolo' is a correct backfill.
    """
    inspector = inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("detections")}

    if "detector" in columns:
        return

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "ALTER TABLE detections ADD COLUMN detector VARCHAR(32) NOT NULL "
            "DEFAULT 'yolo'"
        )


def _ensure_pipeline_job_target_asset_column(engine) -> None:
    """
    Issue #390: a look_harder job names the one photo it acts on. NULL is
    correct for every existing job -- all of them were library-wide.
    """
    inspector = inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("pipeline_jobs")}

    if "target_immich_asset_id" in columns:
        return

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "ALTER TABLE pipeline_jobs ADD COLUMN target_immich_asset_id VARCHAR(255)"
        )


def _ensure_pipeline_job_full_scan_column(engine) -> None:
    """
    Issue #440: scan/full_pipeline jobs record whether they ran a full scan.
    Existing rows default to false. The flag only selects the mode of a job
    that hasn't run yet, so finished jobs are unaffected, and a queued job
    running incrementally matches the new default.
    """
    inspector = inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("pipeline_jobs")}

    if "full_scan" in columns:
        return

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "ALTER TABLE pipeline_jobs ADD COLUMN full_scan BOOLEAN NOT NULL DEFAULT 0"
        )


def _ensure_account_active_column(engine) -> None:
    """
    Issue #434: accounts gained an `is_active` flag so photos from a removed or
    disabled account can leave Review. Existing accounts stay active; the next
    startup's `sync_from_config` sets the real value.
    """
    inspector = inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("immich_accounts")}

    if "is_active" in columns:
        return

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "ALTER TABLE immich_accounts ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT 1"
        )


def _cleanup_dangling_pet_occurrences(engine) -> None:
    """
    Issue #279: before CropClassification gained a cascading relationship to
    PetOccurrence, deleting a CropClassification (most commonly via the
    Repair action's `session.delete(detection)`) left its PetOccurrence row
    behind, pointing at a crop_classification_id that no longer resolves --
    which crashed GET /dogs/{id}/insights/top-photos with an AttributeError
    on `occurrence.classification.crop_id`. The relationship now cleans
    these up going forward; this removes any that already accumulated on a
    database created before that fix. Runs on every startup rather than
    being gated on a schema check -- it's a cheap, idempotent no-op once
    none remain.
    """
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "DELETE FROM pet_occurrences "
            "WHERE crop_classification_id NOT IN "
            "(SELECT id FROM crop_classifications)"
        )


def _disable_learn_schedules(engine) -> None:
    """
    Issue #313: a scheduled Learn job has no way to supply the identity and
    reference directory Learn needs, so it always failed with "reference
    directory not found" the moment it fired -- review corrections are
    already learned immediately at review time
    (ClassificationCorrectionService -> Learner.learn_image()), so there was
    never anything for a scheduled Learn job to do. Disables any Learn
    schedule left enabled from before that option was removed, rather than
    leaving it to keep failing on its next tick. Runs on every startup
    rather than being gated on a schema check -- it's a cheap, idempotent
    no-op once none remain.
    """
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "UPDATE pipeline_schedules SET enabled = 0 "
            "WHERE operation = 'LEARN' AND enabled = 1"
        )
