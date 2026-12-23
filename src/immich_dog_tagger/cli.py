"""
Command line interface for Immich Dog Tagger.
"""

import argparse
import logging
import os
from pathlib import Path

from sqlalchemy.orm import Session

from .config import ConfigError, load_config
from .database import SchemaTooNewError, create_database
from .downloader import Downloader
from .enums import ClassificationMode, PipelineOperation
from .immich import ImmichClient
from .policy import DEFAULT_POLICY
from .review_export import ReviewExporter
from .review_import import ReviewImporter
from .runtime import get_embedder
from .services.accounts import (
    AccountResolutionError,
    AccountService,
    build_immich_client,
    resolve_account,
)
from .services.albums import AlbumService
from .services.backup import BackupError, BackupService
from .services.correction import ClassificationCorrectionService
from .services.derived_data import DerivedDataService
from .services.job_execution import create_pipeline_job_runner
from .services.jobs import PipelineJobService
from .services.learner import Learner
from .services.pet_occurrences import PetOccurrenceService
from .services.review_query import ReviewQueryService
from .services.status import PipelinePlan, StatusService
from .services.sync import IMMICH_PERMISSIONS_DOC_URL, SyncService
from .services.sync_audit import SyncAuditService
from .services.sync_policy import SyncPolicy
from .services.tags import TagService


def run_operation_job(
    session: Session,
    config,
    operation: PipelineOperation,
    *,
    options: dict | None = None,
    account_id: int | None = None,
    full_scan: bool = False,
) -> dict:
    operation_options = {}

    if options is not None:
        operation_options[operation] = options

    runner = create_pipeline_job_runner(
        session,
        config,
        operation_options=operation_options,
    )

    service = PipelineJobService(
        session,
        repository=runner.repository,
    )

    job = service.create_job(
        operation=operation,
        account_id=account_id,
        full_scan=full_scan,
    )

    try:
        result = runner.run_job(job.id)
    except (RuntimeError, ValueError) as exc:
        print(f"Job {job.id} failed: {exc}")
        raise SystemExit(1) from exc

    return result if isinstance(result, dict) else {}


def _resolve_account_selection(
    session: Session,
    config,
    account_name: str | None,
) -> list[int | None]:
    """
    Resolve a CLI `--account NAME` option to the list of account_ids an
    account-scoped command (scan/download/sync/pipeline) should run for.

    `account_name=None` (the flag omitted) means "every configured
    account" -- one entry per `Config.accounts`, run in turn with per-account
    failure isolation by the caller, mirroring the per-identity isolation
    `SyncService` already has (issues #243/#259). A named account resolves
    to just that one account_id.
    """

    AccountService(session).sync_from_config(config)

    if account_name is not None:
        account = AccountService(session).get_by_name(account_name)

        if account is None or account_name not in {
            a.name for a in config.enabled_accounts
        }:
            print(f"No configured account named {account_name!r}")
            raise SystemExit(1)

        return [account.id]

    if not config.accounts:
        # Nothing configured at all (no CONFIG_FILE, no IMMICH_API_KEY) --
        # a single implicit run, exactly the pre-#346 behavior of building
        # a client from an empty Config.immich_api_key and letting it fail
        # wherever it's actually used, not preemptively here.
        return [None]

    return [
        AccountService(session).get_by_name(account.name).id
        for account in config.enabled_accounts
    ]


def _account_label(session: Session, account_id: int | None, multi: bool) -> str:
    if not multi or account_id is None:
        return ""

    account = AccountService(session).get(account_id)
    return f"[{account.name}] " if account else ""


def backup_command(args) -> None:
    config = load_config()
    svc = BackupService(config.state_dir)
    try:
        result = svc.create_backup()
        print(f"Backup created: {result.path}")
        print(f"Size: {result.size_bytes} bytes")
        print(f"Created at: {result.created_at.isoformat()}")
    except BackupError as exc:
        print(f"Backup failed: {exc}")
        raise SystemExit(1) from exc


def validate_backup_command(args) -> None:
    from pathlib import Path

    config = load_config()
    svc = BackupService(config.state_dir)
    path = Path(args.path)
    try:
        svc.validate_backup(path)
        print(f"Backup is valid: {path}")
    except BackupError as exc:
        print(f"Backup invalid: {exc}")
        raise SystemExit(1) from exc


def restore_command(args) -> None:
    from pathlib import Path

    config = load_config()
    svc = BackupService(config.state_dir)
    path = Path(args.path)
    try:
        rollback = svc.restore_backup(path)
        print(f"Restored from: {path}")
        print(f"Rollback copy: {rollback}")
    except BackupError as exc:
        print(f"Restore failed: {exc}")
        raise SystemExit(1) from exc


def check_derived_data_command(args) -> None:
    config = load_config()
    engine = create_database(config.state_dir)
    with Session(engine) as session:
        svc = DerivedDataService(session, config.cache_dir)

        if getattr(args, "repair", False):
            summary = svc.repair()
            print(f"Repaired {summary.total_repaired} item(s):")
            print(f"  Routed back to download:   {summary.downloads_repaired}")
            print(f"  Routed back to detect:     {summary.crops_repaired}")
            print(f"  Orphaned examples removed: {summary.examples_removed}")
            if summary.failed:
                print(f"  Failed:                    {summary.failed}")
            print()
            report = svc.check()
        else:
            report = svc.check()

    if report.healthy:
        print("Derived data: all referenced artifacts present")
    else:
        print(f"Derived data: {report.total_missing} missing artifact(s)")
        print(f"  Missing downloads:          {len(report.missing_downloads)}")
        print(f"  Missing crops:              {len(report.missing_crops)}")
        print(f"  Missing embedding sources:  {len(report.missing_embedding_sources)}")
        print()
        for line in DerivedDataService.rebuild_guidance(report):
            print(line)
        raise SystemExit(1)


def backfill_occurrences_command(args) -> None:
    config = load_config()

    engine = create_database(config.state_dir)

    with Session(engine) as session:
        processed = PetOccurrenceService(session).sync_all()

    print(f"Processed {processed} classification(s)")


def config_check_command(args) -> None:
    config = load_config()

    config_file = os.environ.get("CONFIG_FILE", "")
    source = (
        "config file"
        if config_file and Path(config_file).is_file()
        else "environment variables"
    )

    print("Immich:")
    print(f"  Configuration source: {source}")
    print(f"  URL: {config.immich_url}")

    if config.accounts:
        names = ", ".join(account.name for account in config.accounts)
        print(f"  Accounts: {len(config.accounts)} ({names})")
    else:
        print("  Accounts: none configured")

    print()
    print("Storage:")
    print(f"  State directory: {config.state_dir}")


def init_db_command(args) -> None:
    config = load_config()

    create_database(config.state_dir)

    print(f"Database initialized: {config.state_dir / 'state.db'}")


def test_immich_command(args) -> None:
    config = load_config()

    client = ImmichClient(
        config.immich_url,
        config.immich_api_key,
        timeout=config.immich_timeout_seconds,
    )

    assets = client.list_assets()

    print(f"Found {len(assets)} assets")


def scan_command(args) -> None:
    config = load_config()

    engine = create_database(config.state_dir)

    any_failed = False

    with Session(engine) as session:
        account_ids = _resolve_account_selection(session, config, args.account)
        multi = len(account_ids) > 1

        for account_id in account_ids:
            label = _account_label(session, account_id, multi)

            try:
                result = run_operation_job(
                    session,
                    config,
                    PipelineOperation.SCAN,
                    account_id=account_id,
                    full_scan=args.full,
                )
            except SystemExit:
                any_failed = True
                continue

            print(f"{label}New assets: {result.get('scanned', 0)}")

    if any_failed:
        raise SystemExit(1)


def download_command(args) -> None:
    config = load_config()

    engine = create_database(config.state_dir)

    any_failed = False

    with Session(engine) as session:
        account_ids = _resolve_account_selection(session, config, args.account)
        multi = len(account_ids) > 1

        for account_id in account_ids:
            label = _account_label(session, account_id, multi)

            try:
                resolved = resolve_account(session, config, account_id)
            except AccountResolutionError as exc:
                print(f"{label}{exc}")
                any_failed = True
                continue

            client = build_immich_client(config, resolved)

            downloader = Downloader(
                client,
                session,
                config.cache_dir,
            )

            try:
                count = downloader.download_pending(
                    limit=args.limit,
                    account_id=account_id,
                )
            except RuntimeError as exc:
                print(f"{label}Download failed: {exc}")
                any_failed = True
                continue

            print(f"{label}Downloaded: {count}")

    if any_failed:
        raise SystemExit(1)


def detect_command(args) -> None:
    config = load_config()

    engine = create_database(
        config.state_dir,
    )

    with Session(engine) as session:
        result = run_operation_job(
            session,
            config,
            PipelineOperation.DETECT,
            options={
                "limit": args.limit,
            },
        )

        print(f"Processed: {result.get('processed', 0)}")
        print(f"Detections: {result.get('detections', 0)}")
        print(f"Dogs: {result.get('dogs', 0)}")
        print(f"Cats: {result.get('cats', 0)}")
        print(f"Failed: {result.get('failed', 0)}")


def classify_command(args) -> None:
    config = load_config()

    engine = create_database(
        config.state_dir,
    )

    with Session(engine) as session:
        mode = ClassificationMode.ALL if args.all else ClassificationMode.PENDING

        result = run_operation_job(
            session,
            config,
            PipelineOperation.CLASSIFY,
            options={
                "limit": args.limit,
                "threshold": args.threshold,
                "mode": mode,
            },
        )

    print(f"Classified: {result.get('classified', 0)}")

    for identity, count in result.get("identities", {}).items():
        print(f"{identity}: {count}")


def reembed_command(args) -> None:
    """
    Recompute every stored vector with the current embedding model (ADR-010), then reclassify --
    the same REEMBED job Overview > Manual Operations runs (issue #373).
    """
    config = load_config()

    engine = create_database(
        config.state_dir,
    )

    with Session(engine) as session:
        result = run_operation_job(
            session,
            config,
            PipelineOperation.REEMBED,
        )

    print(
        f"Examples re-embedded: {result.get('examples_reembedded', 0)} "
        f"(skipped, missing crop file: {result.get('examples_skipped', 0)})"
    )
    print(
        f"Classifications re-embedded: {result.get('classifications_reembedded', 0)} "
        f"(skipped, missing crop file: {result.get('classifications_skipped', 0)})"
    )
    print(
        f"Reclassify pass {result.get('reclassify_pass_id')}: "
        f"{result.get('reclassify_status')}, changed: {result.get('changed_count', 0)}"
    )


def reclassify_command(args) -> None:
    """
    Recompute AUTO predictions against the current examples -- the same RECLASSIFY job
    Overview > Manual Operations runs (issue #373). Reviewed labels are never touched.
    """
    config = load_config()

    engine = create_database(
        config.state_dir,
    )

    with Session(engine) as session:
        result = run_operation_job(
            session,
            config,
            PipelineOperation.RECLASSIFY,
        )

    print(f"Reclassify pass {result.get('pass_id')}: {result.get('message', '')}")
    print(f"Eligible: {result.get('eligible_count', 0)}")
    print(f"Confident: {result.get('confident_count', 0)}")
    print(f"Needs review: {result.get('needs_review_count', 0)}")
    print(f"Unknown: {result.get('unknown_count', 0)}")
    print(f"Changed: {result.get('changed_count', 0)}")


def learn_command(args) -> None:
    config = load_config()

    engine = create_database(
        config.state_dir,
    )

    with Session(engine) as session:
        result = run_operation_job(
            session,
            config,
            PipelineOperation.LEARN,
            options={
                "identity": args.identity,
                "directory": args.directory,
                "species": args.species,
            },
        )

    print(f"Learned examples: {result.get('imported', 0)}")


def classify_list_command(args) -> None:
    config = load_config()

    engine = create_database(
        config.state_dir,
    )

    with Session(engine) as session:
        service = ReviewQueryService(session)

        classifications = service.classifications(
            limit=args.limit,
            identity=args.identity,
            unknown=args.unknown,
        )

    print(f"{'ID':<8}{'Identity':<12}{'Similarity':<14}{'File':<40}Match")

    for item in classifications:
        print(
            f"{item.classification_id:<8}"
            f"{item.prediction.identity or 'Unknown'!s:<12}"
            f"{item.prediction.similarity:<14.4f}"
            f"{item.filename:<40}"
            f"{item.matched_example_path or ''}"
        )


def review_command(args) -> None:
    config = load_config()

    engine = create_database(
        config.state_dir,
    )

    with Session(engine) as session:
        service = ReviewQueryService(session)
        summary = service.summary()

    print(f"Total classifications: {summary.total}")
    print()

    print("Identity")
    print("--------")

    for identity, count in sorted(summary.identities.items()):
        print(f"{identity:<12}{count}")

    print(f"{'Unknown':<12}{summary.unknown}")

    print()
    print("Confidence")
    print("----------")

    for bucket, count in summary.confidence_buckets.items():
        print(f"{bucket:<12}{count}")


def export_review_command(args) -> None:
    config = load_config()

    engine = create_database(config.state_dir)

    with Session(engine) as session:
        review = ReviewQueryService(session)

        items = review.classifications(
            limit=args.limit,
        )

    exporter = ReviewExporter()

    count = exporter.export(
        items,
        config.cache_dir / "review",
    )

    print(f"Exported: {count}")


def import_review_command(args) -> None:
    config = load_config()

    engine = create_database(
        config.state_dir,
    )

    embedder = get_embedder()

    with Session(engine) as session:
        learner = Learner(
            embedder,
            session,
        )

        importer = ReviewImporter(
            learner,
        )

        if args.dry_run:
            plan = importer.plan_import(
                config.cache_dir / "review" / "confirmed",
            )

            print("Would import:")

            for identity, count in plan.identities.items():
                print(f"{identity}: {count}")

            print()
            print(f"Total: {plan.total}")

        else:
            summary = importer.import_confirmed(
                config.cache_dir / "review" / "confirmed",
            )

            print(f"Imported: {summary.imported}")

            for identity, count in summary.identities.items():
                print(f"{identity}: {count}")


def active_review_command(args) -> None:
    config = load_config()

    engine = create_database(
        config.state_dir,
    )

    with Session(engine) as session:
        review = ReviewQueryService(session)

        items = review.active_review(
            threshold=args.threshold,
        )

    exporter = ReviewExporter()

    count = exporter.export(
        items,
        config.cache_dir / "review" / "active",
    )

    print(f"Exported: {count}")


def review_apply_command(args) -> None:
    config = load_config()

    engine = create_database(
        config.state_dir,
    )

    embedder = get_embedder()

    with Session(engine) as session:
        learner = Learner(
            embedder,
            session,
        )

        correction = ClassificationCorrectionService(
            session,
            learner,
        )

        correction.correct(
            args.classification_id,
            args.identity,
        )

        session.commit()

    print(f"Applied review: {args.classification_id} -> {args.identity}")


def status_command(args) -> None:
    config = load_config()

    engine = create_database(config.state_dir)

    with Session(engine) as session:
        service = StatusService(session)
        summary = service.summary()

    print(f"Assets:             {summary.assets}")
    print(f"Detections:         {summary.detections}")
    print(f"Crops:              {summary.crops}")
    print(f"Classifications:    {summary.classifications}")
    print(f"Identities:         {summary.identities}")
    print(f"Embedding examples: {summary.examples}")
    print(f"Unknown:            {summary.unknown}")
    print(f"Low confidence:     {summary.low_confidence}")
    print()
    print("Learning")
    print("--------")
    print("Examples by source:")
    for source, count in summary.examples_by_source.items():
        print(f"  {source}: {count}")
    print("Review actions by type:")
    for action, count in summary.review_actions_by_type.items():
        print(f"  {action}: {count}")

    if args.verbose:
        print()

        print("Failures")
        print("--------")
        print(f"Download failures:          {summary.download_failed}")
        print(f"Detection failures:         {summary.detection_failed}")
        print(f"Classification failures:    {summary.classification_failed}")

        diagnostics = service.diagnostics()
        print()
        print("Diagnostics")
        print("-----------")
        for key, value in diagnostics.items():
            print(f"{key}:\t{value}")


def _print_drift(label: str, report) -> None:
    for drift in report.drifts:
        print(
            f"{label}{drift.species}/{drift.identity} ({drift.expected} expected): "
            f"{len(drift.missing_tag)} missing tag, "
            f"{len(drift.missing_from_album)} missing from album, "
            f"{len(drift.extra_in_tag)} extra in tag, "
            f"{len(drift.extra_in_album)} extra in album"
        )


def _print_audit_failures(label: str, failures) -> None:
    for failure in failures:
        print(f"{label}FAILED {failure.species}/{failure.identity}: {failure.message}")

    if any(failure.permission_error for failure in failures):
        print(
            f"{label}Immich rejected some photos with no_permission. If the API key "
            "lacks a permission, every write fails; if only a few photos fail, "
            "they belong to another Immich account. "
            f"See {IMMICH_PERMISSIONS_DOC_URL}"
        )


def _sync_audit_account(
    session,
    config,
    account_id,
    label: str,
    *,
    repair: bool,
    prune: bool,
) -> bool:
    """Audit (read-only) or repair one account's Immich tag/album drift (issue #407).
    Returns True when the account still needs attention: drift found by an audit, or a repair
    that could not fix everything."""
    try:
        resolved = resolve_account(session, config, account_id)
    except AccountResolutionError as exc:
        print(f"{label}{exc}")
        return True

    client = build_immich_client(config, resolved)

    audit = SyncAuditService(
        SyncService(
            session,
            AlbumService(client),
            policy=SyncPolicy(album_minimum_assets=config.album_min_photos),
            tags=TagService(client),
            account_id=account_id,
        ),
        client=client,
        cache_dir=config.cache_dir,
    )

    if not repair:
        report = audit.audit()
        print(f"{label}Checked {report.checked} identity/ies")
        _print_drift(label, report)
        _print_audit_failures(label, report.failures)

        if report.clean:
            print(f"{label}Immich matches state.db")
            return False

        print(
            f"{label}Drift: {report.missing_tag} missing tag, "
            f"{report.missing_from_album} missing from album, {report.extras} extra. "
            "Run `sync --repair` to fix."
        )
        return True

    result = audit.repair(prune=prune)
    _print_drift(label, result.report)
    print(
        f"{label}Repaired: {result.added_tags} tag(s) added, "
        f"{result.added_to_albums} album member(s) added, {result.removed} removed"
    )

    if result.retired:
        print(
            f"{label}Retired {result.retired} photo(s) no longer in Immich; "
            "re-run `sync --repair` to confirm everything else is in sync."
        )
    _print_audit_failures(label, result.failures)
    return bool(result.failures)


def sync_command(args) -> None:
    config = load_config()

    engine = create_database(
        config.state_dir,
    )

    any_failed = False

    with Session(engine) as session:
        account_ids = _resolve_account_selection(session, config, args.account)
        multi = len(account_ids) > 1

        for account_id in account_ids:
            label = _account_label(session, account_id, multi)

            if args.audit or args.repair:
                if _sync_audit_account(
                    session,
                    config,
                    account_id,
                    label,
                    repair=args.repair,
                    prune=not args.no_prune,
                ):
                    any_failed = True

                continue

            if args.dry_run:
                try:
                    resolved = resolve_account(session, config, account_id)
                except AccountResolutionError as exc:
                    print(f"{label}{exc}")
                    any_failed = True
                    continue

                client = build_immich_client(config, resolved)

                service = SyncService(
                    session,
                    AlbumService(client),
                    policy=SyncPolicy(album_minimum_assets=config.album_min_photos),
                    tags=TagService(client),
                    account_id=account_id,
                )

                summary = service.sync(
                    dry_run=True,
                )

                print(f"{label}Would sync:")

                for item in summary.identities:
                    print(f"{label}{item.identity}: {item.assets}")

                skipped = (
                    summary.skipped_low_confidence
                    + summary.skipped_unknown
                    + summary.skipped_missing_asset
                )

                if skipped:
                    print(f"{label}Skipped {skipped} classification(s):")
                    print(
                        f"{label}  {summary.skipped_low_confidence} below confidence threshold"
                    )
                    print(f"{label}  {summary.skipped_unknown} unidentified")
                    print(
                        f"{label}  {summary.skipped_missing_asset} missing asset data"
                    )

                continue

            try:
                result = run_operation_job(
                    session,
                    config,
                    PipelineOperation.SYNC,
                    account_id=account_id,
                )
            except SystemExit:
                any_failed = True
                continue

            for item in result.get("items", []):
                print(f"{label}{item['identity']}: {item['assets']}")

            failed = result.get("failed_identities", 0)

            if failed:
                print(
                    f"{label}Failed to sync {failed} identity/ies (see logs for details)"
                )

                if result.get("permission_error"):
                    print(
                        f"{label}This looks like a missing Immich API key permission "
                        f"-- see {IMMICH_PERMISSIONS_DOC_URL}"
                    )

    if any_failed:
        raise SystemExit(1)


def pipeline_command(args) -> None:
    config = load_config()

    engine = create_database(
        config.state_dir,
    )

    with Session(engine) as session:
        if args.dry_run:
            status = StatusService(session)
            plan = status.pipeline_plan()

            print("Pipeline dry run")
            print()

            def print_pipeline_plan(plan: PipelinePlan, limit: int | None) -> None:
                if plan.pending_download:
                    print(f"Would download {plan.pending_download} assets")
                else:
                    print("No pending downloads")

                if plan.pending_detection:
                    print(f"Would detect dogs in {plan.pending_detection} assets")
                else:
                    print("No pending detections")

                if plan.pending_classification:
                    print(f"Would classify {plan.pending_classification} crops")
                else:
                    print("No pending classifications")

                if limit:
                    print()
                    print(f"Limit: {limit} items per stage")

            print_pipeline_plan(plan, args.limit)

            print()
            print("No changes made.")
            return

        account_ids = _resolve_account_selection(session, config, args.account)
        multi = len(account_ids) > 1
        any_failed = False

        for account_id in account_ids:
            label = _account_label(session, account_id, multi)

            try:
                result = run_operation_job(
                    session,
                    config,
                    PipelineOperation.FULL_PIPELINE,
                    options={
                        "limit": args.limit,
                        "force": args.force,
                        "progress_callback": lambda message, label=label: print(
                            f"{label}{message}", flush=True
                        ),
                    },
                    account_id=account_id,
                    full_scan=args.full,
                )
            except SystemExit:
                any_failed = True
                continue

            print(f"{label}Pipeline complete")
            print(f"{label}Assets scanned:     {result.get('scanned', 0)}")
            print(f"{label}Downloaded:         {result.get('downloaded', 0)}")
            print(f"{label}Dogs detected:      {result.get('detected', 0)}")
            print(f"{label}Classified:         {result.get('classified', 0)}")

    if any_failed:
        raise SystemExit(1)


def main(argv: list[str] | None = None) -> None:
    # Without a root handler, logger.info(...) calls throughout the app
    # (e.g. pipeline batch progress) are silently dropped -- see
    # api/app.py's identical setup for the uvicorn-served process.
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    parser = argparse.ArgumentParser(
        prog="immich-dog-tagger",
        description="AI-assisted dog detection and tagging for Immich",
    )

    subparsers = parser.add_subparsers(dest="command")

    scan_parser = subparsers.add_parser(
        "scan",
        help="Scan Immich for new assets",
    )

    scan_parser.add_argument(
        "--account",
        help="Only scan this configured account (default: every configured account)",
    )

    scan_parser.add_argument(
        "--full",
        action="store_true",
        help="List every Immich asset and reconcile deletions (default: incremental)",
    )

    subparsers.add_parser(
        "config-check",
        help="Display loaded configuration",
    )

    subparsers.add_parser(
        "init-db",
        help="Initialize local state database",
    )

    subparsers.add_parser(
        "test-immich",
        help="Test Immich connection",
    )

    download_parser = subparsers.add_parser(
        "download",
        help="Download pending assets",
    )

    download_parser.add_argument(
        "--account",
        help="Only download this configured account (default: every configured account)",
    )

    download_parser.add_argument(
        "--limit",
        type=int,
        help="Maximum number of assets to download",
    )

    detect_parser = subparsers.add_parser(
        "detect",
        help="Run dog detection",
    )

    detect_parser.add_argument(
        "--limit",
        type=int,
        help="Maximum number of images to process",
    )

    classify_parser = subparsers.add_parser(
        "classify",
        help="Classify dog crops",
    )

    classify_parser.add_argument(
        "--limit",
        type=int,
        help="Maximum number of crops to classify",
    )

    classify_parser.add_argument(
        "--threshold",
        type=float,
        default=DEFAULT_POLICY.confident_threshold,
        help="Minimum confidence required for identity assignment",
    )

    classify_parser.add_argument(
        "--all",
        action="store_true",
        help="Reclassify already classified crops",
    )

    subparsers.add_parser(
        "reembed",
        help=(
            "Recompute every stored embedding with the current model, then reclassify "
            "(run after an embedding model upgrade)"
        ),
    )

    subparsers.add_parser(
        "reclassify",
        help="Recompute automatic predictions from current examples (reviewed labels are kept)",
    )

    learn_parser = subparsers.add_parser(
        "learn",
        help="Add reference examples for a dog or cat identity from images",
    )

    learn_parser.add_argument(
        "identity",
    )

    learn_parser.add_argument(
        "directory",
    )

    learn_parser.add_argument(
        "--species",
        choices=["dog", "cat"],
        default="dog",
        help="Species of the identity being taught (default: dog)",
    )

    classify_list_parser = subparsers.add_parser(
        "classify-list",
        help="List crop classifications",
    )

    classify_list_parser.add_argument(
        "--limit",
        type=int,
        help="Maximum number of classifications to show",
    )

    classify_list_parser.add_argument(
        "--identity",
        help="Filter by identity",
    )

    classify_list_parser.add_argument(
        "--unknown",
        action="store_true",
        help="Show only unknown classifications",
    )

    classify_list_parser.add_argument(
        "--confidence-below",
        type=float,
        help="Show classifications below confidence threshold",
    )

    subparsers.add_parser(
        "review",
        help="Show classification statistics",
    )

    export_parser = subparsers.add_parser(
        "export-review",
        help="Export classifications for review",
    )

    export_parser.add_argument(
        "--limit",
        type=int,
    )

    import_review_parser = subparsers.add_parser(
        "import-review",
        help="Import confirmed review images",
    )

    import_review_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show import plan without importing",
    )

    active_review_parser = subparsers.add_parser(
        "active-review",
        help="Export uncertain classifications for review",
    )

    active_review_parser.add_argument(
        "--threshold",
        type=float,
        default=DEFAULT_POLICY.confident_threshold,
    )

    review_apply_parser = subparsers.add_parser(
        "review-apply",
        help="Apply a reviewed classification",
    )

    review_apply_parser.add_argument(
        "classification_id",
        type=int,
    )

    review_apply_parser.add_argument(
        "identity",
    )

    status_parser = subparsers.add_parser(
        "status",
        help="Show pipeline status",
    )

    status_parser.add_argument(
        "--verbose",
        action="store_true",
        help="Show diagnostic information",
    )

    sync_parser = subparsers.add_parser(
        "sync",
        help="Synchronize classifications to Immich albums",
    )

    sync_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show changes without modifying Immich",
    )

    sync_parser.add_argument(
        "--account",
        help="Only sync this configured account (default: every configured account)",
    )

    sync_mode = sync_parser.add_mutually_exclusive_group()

    sync_mode.add_argument(
        "--audit",
        action="store_true",
        help="Compare Immich's real tag/album membership to state.db and report drift "
        "(read-only; exits non-zero when drift is found)",
    )

    sync_mode.add_argument(
        "--repair",
        action="store_true",
        help="Bring Immich's tags/albums back in line with state.db: add what is missing and "
        "remove photos state.db no longer assigns. Safe to re-run",
    )

    sync_parser.add_argument(
        "--no-prune",
        action="store_true",
        help="With --repair, only add missing tags/album members; never remove",
    )

    pipeline_parser = subparsers.add_parser(
        "pipeline",
        help="Run complete processing pipeline",
    )

    pipeline_parser.add_argument(
        "--limit",
        type=int,
        help="Maximum number of items processed per stage",
    )

    pipeline_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show pipeline plan without running",
    )

    pipeline_parser.add_argument(
        "--force",
        action="store_true",
        help="Reprocess existing assets",
    )

    pipeline_parser.add_argument(
        "--account",
        help="Only run this configured account (default: every configured account)",
    )

    pipeline_parser.add_argument(
        "--full",
        action="store_true",
        help="List every Immich asset and reconcile deletions (default: incremental)",
    )

    subparsers.add_parser(
        "backup",
        help="Create a backup of state.db",
    )

    validate_backup_parser = subparsers.add_parser(
        "validate-backup",
        help="Validate a state.db backup file",
    )
    validate_backup_parser.add_argument("path", help="Path to the backup file")

    restore_parser = subparsers.add_parser(
        "restore",
        help="Restore state.db from a backup (creates rollback copy first)",
    )
    restore_parser.add_argument("path", help="Path to the backup file to restore")

    check_derived_data_parser = subparsers.add_parser(
        "check-derived-data",
        help="Check for missing derived artifacts (crops, embeddings, downloads)",
    )
    check_derived_data_parser.add_argument(
        "--repair",
        action="store_true",
        help=(
            "Route assets with a missing cached original or crop file back "
            "through download/detect instead of only reporting them"
        ),
    )

    subparsers.add_parser(
        "backfill-occurrences",
        help="Rebuild pet occurrence facts from current classification state (issue #94)",
    )

    args = parser.parse_args(argv)

    try:
        dispatch_command(parser, args)
    except ConfigError as e:
        print(f"Configuration error: {e}")
        raise SystemExit(1) from None
    except (SchemaTooNewError, BackupError) as e:
        print(f"Can't open the database: {e}")
        raise SystemExit(1) from None


def dispatch_command(parser: argparse.ArgumentParser, args) -> None:
    if args.command == "config-check":
        config_check_command(args)

    elif args.command == "init-db":
        init_db_command(args)

    elif args.command == "test-immich":
        test_immich_command(args)

    elif args.command == "scan":
        scan_command(args)

    elif args.command == "download":
        download_command(args)

    elif args.command == "detect":
        detect_command(args)

    elif args.command == "classify":
        classify_command(args)

    elif args.command == "reembed":
        reembed_command(args)

    elif args.command == "reclassify":
        reclassify_command(args)

    elif args.command == "learn":
        learn_command(args)

    elif args.command == "classify-list":
        classify_list_command(args)

    elif args.command == "review":
        review_command(args)

    elif args.command == "export-review":
        export_review_command(args)

    elif args.command == "import-review":
        import_review_command(args)

    elif args.command == "active-review":
        active_review_command(args)

    elif args.command == "review-apply":
        review_apply_command(args)

    elif args.command == "status":
        status_command(args)

    elif args.command == "sync":
        sync_command(args)

    elif args.command == "pipeline":
        pipeline_command(args)

    elif args.command == "backup":
        backup_command(args)

    elif args.command == "validate-backup":
        validate_backup_command(args)

    elif args.command == "restore":
        restore_command(args)

    elif args.command == "check-derived-data":
        check_derived_data_command(args)

    elif args.command == "backfill-occurrences":
        backfill_occurrences_command(args)

    else:
        parser.print_help()


if __name__ == "__main__":
    main()
