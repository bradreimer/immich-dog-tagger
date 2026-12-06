import logging
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from immich_dog_tagger.classifier import IdentityClassifier
from immich_dog_tagger.config import Config
from immich_dog_tagger.crops import CropWriter
from immich_dog_tagger.downloader import Downloader
from immich_dog_tagger.enums import (
    AssetStatus,
    ClassificationMode,
    PipelineOperation,
    Species,
)
from immich_dog_tagger.immich import ImmichClient
from immich_dog_tagger.models import Crop
from immich_dog_tagger.runtime import get_embedder, get_look_harder_detector
from immich_dog_tagger.scanner import Scanner
from immich_dog_tagger.services.accounts import (
    AccountService,
    ResolvedAccount,
    build_immich_client,
    resolve_account,
    resolve_asset_account,
)
from immich_dog_tagger.services.albums import AlbumService
from immich_dog_tagger.services.app_settings import AppSettingsService
from immich_dog_tagger.services.asset_repair import AssetRepairService
from immich_dog_tagger.services.classification import ClassificationService
from immich_dog_tagger.services.detection import DetectionService
from immich_dog_tagger.services.job_runner import JobProgressReporter, PipelineJobRunner
from immich_dog_tagger.services.jobs import PipelineJobRepository, PipelineJobService
from immich_dog_tagger.services.learner import Learner
from immich_dog_tagger.services.pipeline import PipelineService, PipelineSummary
from immich_dog_tagger.services.reclassify import ReclassifyService
from immich_dog_tagger.services.reembed import ReembedService
from immich_dog_tagger.services.sync import IMMICH_PERMISSIONS_DOC_URL, SyncService
from immich_dog_tagger.services.sync_policy import SyncPolicy
from immich_dog_tagger.services.tags import TagService
from immich_dog_tagger.yolo_detector import YOLODetector

logger = logging.getLogger(__name__)


def create_pipeline_job_runner(
    session: Session,
    config: Config,
    operation_options: dict[PipelineOperation, dict] | None = None,
) -> PipelineJobRunner:
    repository = PipelineJobRepository(session)
    service = PipelineJobService(session, repository=repository)

    options = operation_options or {}

    handlers = {
        PipelineOperation.SCAN: _scan_handler(
            session,
            config,
            options.get(PipelineOperation.SCAN, {}),
        ),
        PipelineOperation.DETECT: _detect_handler(
            session,
            config,
            options.get(PipelineOperation.DETECT, {}),
        ),
        PipelineOperation.EMBED: _embed_handler(
            session,
            options.get(PipelineOperation.EMBED, {}),
        ),
        PipelineOperation.CLASSIFY: _classify_handler(
            session,
            options.get(PipelineOperation.CLASSIFY, {}),
        ),
        PipelineOperation.RECLASSIFY: _reclassify_handler(
            session,
            options.get(PipelineOperation.RECLASSIFY, {}),
        ),
        PipelineOperation.LEARN: _learn_handler(
            session,
            options.get(PipelineOperation.LEARN, {}),
        ),
        PipelineOperation.SYNC: _sync_handler(
            session,
            config,
            options.get(PipelineOperation.SYNC, {}),
        ),
        PipelineOperation.FULL_PIPELINE: _full_pipeline_handler(
            session,
            config,
            options.get(PipelineOperation.FULL_PIPELINE, {}),
        ),
        PipelineOperation.REEMBED: _reembed_handler(
            session,
            options.get(PipelineOperation.REEMBED, {}),
        ),
        PipelineOperation.LOOK_HARDER: _look_harder_handler(
            session,
            config,
        ),
    }

    return PipelineJobRunner(
        repository=repository,
        service=service,
        handlers=handlers,
    )


def _account_for_job(
    session: Session,
    config: Config,
    progress: JobProgressReporter,
) -> ResolvedAccount:
    """
    Resolve the Immich account this job runs against: its own `account_id`,
    or the default account for a local-only/legacy job with none set (see
    `services.accounts.resolve_account`). Issue #346: every account-touching
    handler (scan/sync/full_pipeline) goes through this rather than a single
    process-wide client/account, so each job only ever talks to -- and tags
    new Assets with -- the one Immich library it was created for.
    """

    return resolve_account(session, config, progress.job.account_id)


def _accounts_for_job(
    session: Session,
    config: Config,
    progress: JobProgressReporter,
) -> list[ResolvedAccount]:
    """
    Every account a job should run against. A job with its own `account_id`
    runs for just that account; a job with none (created from the API or a
    schedule with no account selected) runs for every configured account in
    turn, per docs/specs/multi-immich-account-sync.md FR-3 -- the same
    fan-out the CLI's `_resolve_account_selection` does. With zero or one
    configured account this is the single default account, unchanged.
    """

    if progress.job.account_id is not None or len(config.enabled_accounts) < 2:
        return [_account_for_job(session, config, progress)]

    service = AccountService(session)
    service.sync_from_config(config)

    return [
        resolve_account(session, config, service.get_by_name(account.name).id)
        for account in config.enabled_accounts
    ]


def _run_for_each_account[T](
    accounts: list[ResolvedAccount],
    progress: JobProgressReporter,
    description: str,
    run_account: Callable[[ResolvedAccount], T],
) -> tuple[list[T], int]:
    """
    Run `run_account` for each account in turn and return the per-account
    results plus the number of accounts that failed. With several accounts one
    account's bad key or network error is logged, named in the job's progress
    message, and does not stop the rest (spec FR-3/FR-5 per-account failure
    isolation); if every account fails the job fails. With a single account
    the error propagates unchanged. Cancel is honored between accounts.
    """

    multi = len(accounts) > 1
    results: list[T] = []
    failed: list[str] = []

    for account in accounts:
        if multi and progress.is_cancel_requested():
            break

        try:
            results.append(run_account(account))
        except Exception as error:
            if not multi:
                raise

            logger.exception("%s failed for account %s", description, account.name)
            progress.message(f"[{account.name}] failed: {error}")
            failed.append(account.name)

    if failed:
        if len(failed) == len(accounts):
            raise RuntimeError(
                f"{description} failed for every account ({', '.join(failed)})"
            )

        progress.message(f"Failed for account(s): {', '.join(failed)}")

    return results, len(failed)


def _create_client(config: Config, account: ResolvedAccount) -> ImmichClient:
    """
    Thin wrapper kept as its own module-level name (rather than calling
    `build_immich_client` directly) so tests can monkeypatch this one seam
    to avoid real network calls, the same way they patched the pre-#346
    single-argument `_create_client(config)`.
    """

    return build_immich_client(config, account)


def _scan_handler(
    session: Session,
    config: Config,
    options: dict,
):
    def run(progress: JobProgressReporter) -> dict[str, int]:
        progress.message("Scanning Immich")

        accounts = _accounts_for_job(session, config, progress)

        def scan_account(account: ResolvedAccount) -> int:
            scanner = Scanner(
                _create_client(config, account),
                session,
                config.cache_dir,
                account_id=account.id,
            )
            scanned = scanner.scan(
                limit=options.get("limit"),
                force=options.get("force", False),
                should_cancel=progress.is_cancel_requested,
                incremental=not progress.job.full_scan,
            )

            if len(accounts) > 1:
                progress.message(f"[{account.name}] Scanned {scanned} assets")

            return scanned

        counts, failed = _run_for_each_account(accounts, progress, "Scan", scan_account)
        scanned = sum(counts)

        progress.message(f"Scanned {scanned} assets")

        if len(accounts) > 1:
            return {"scanned": scanned, "failed_accounts": failed}

        return {"scanned": scanned}

    return run


def _detect_handler(
    session: Session,
    config: Config,
    options: dict,
):
    def run(progress: JobProgressReporter) -> dict[str, int]:
        progress.message("Detecting dogs and cats")

        detector = YOLODetector(config.yolo_model)
        service = DetectionService(
            detector,
            session,
            config.cache_dir,
            CropWriter(
                config.crop_dir,
                config.crop_padding,
            ),
        )

        summary = service.run(
            limit=options.get("limit"),
            force=options.get("force", False),
            should_cancel=progress.is_cancel_requested,
        )

        message = f"Detected {summary.dogs} dog(s) and {summary.cats} cat(s)"

        if summary.failed:
            # Per-asset failures no longer abort the job (issue #194/FR-7) --
            # surface the count here so a partial run is visibly partial
            # rather than looking identical to a fully clean one.
            message += f" ({summary.failed} asset(s) failed)"

        progress.message(message)
        return {
            "processed": summary.processed,
            "detections": summary.detections,
            "dogs": summary.dogs,
            "cats": summary.cats,
            "failed": summary.failed,
        }

    return run


def _embed_handler(
    session: Session,
    options: dict,
):
    def run(progress: JobProgressReporter) -> dict[str, int]:
        pending_crops = session.scalars(
            select(Crop).where(~Crop.classification.has())
        ).all()

        limit = options.get("limit")
        if limit is not None:
            pending_crops = pending_crops[:limit]

        total = len(pending_crops)
        progress.set(
            current=0,
            total=total,
            message="Embedding pending crops",
        )

        if total == 0:
            return {"embedded": 0}

        embedder = get_embedder()
        embedder.embed_batch([crop.path for crop in pending_crops])

        progress.set(
            current=total,
            message=f"Embedded {total} crops",
        )

        return {"embedded": total}

    return run


def _classify_handler(
    session: Session,
    options: dict,
):
    def run(progress: JobProgressReporter) -> dict[str, int]:
        progress.message("Classifying crops")

        embedder = get_embedder()

        # The owner's sensitivity setting (issue #149). Read here rather
        # than at import time so a change takes effect on the next run
        # without a restart.
        policy = AppSettingsService(session).policy()

        classifier = ClassificationService(
            session,
            embedder,
            IdentityClassifier(session, policy=policy),
            policy=policy,
        )

        summary = classifier.classify(
            mode=options.get("mode", ClassificationMode.PENDING),
            limit=options.get("limit"),
            threshold=options.get("threshold"),
            should_cancel=progress.is_cancel_requested,
        )

        progress.message(f"Classified {summary.classified} crops")
        return {
            "classified": summary.classified,
            "identities": summary.identities,
        }

    return run


def _reclassify_handler(
    session: Session,
    options: dict,
):
    def run(progress: JobProgressReporter) -> dict[str, object]:
        progress.message("Reclassifying crops")

        embedder = get_embedder()
        service = ReclassifyService(
            session,
            embedder,
            policy=AppSettingsService(session).policy(),
        )

        result = service.reclassify(
            progress=progress,
            job_id=progress.job.id,
            should_cancel=progress.is_cancel_requested,
        )

        progress.message(f"Reclassify pass {result.pass_id}: {result.message}")

        return {
            "pass_id": result.pass_id,
            "status": result.status.value,
            "eligible_count": result.eligible_count,
            "confident_count": result.confident_count,
            "needs_review_count": result.needs_review_count,
            "unknown_count": result.unknown_count,
            "changed_count": result.changed_count,
            "labeled_example_count": result.labeled_example_count,
            "review_queue_size": result.review_queue_size,
            "message": result.message,
        }

    return run


def _reembed_handler(
    session: Session,
    options: dict,
):
    def run(progress: JobProgressReporter) -> dict[str, object]:
        progress.message("Recomputing embeddings")

        embedder = get_embedder()
        reembed = ReembedService(session, embedder)

        summary = reembed.reembed_all(should_cancel=progress.is_cancel_requested)

        progress.message(
            f"Recomputed {summary.examples_reembedded} example(s) and "
            f"{summary.classifications_reembedded} classification(s); "
            f"{summary.examples_skipped + summary.classifications_skipped} skipped "
            "(missing crop file)"
        )

        policy = AppSettingsService(session).policy()

        result = ReclassifyService(session, embedder, policy=policy).reclassify(
            progress=progress,
            job_id=progress.job.id,
            should_cancel=progress.is_cancel_requested,
        )

        progress.message(f"Reclassify pass {result.pass_id}: {result.message}")

        return {
            "examples_reembedded": summary.examples_reembedded,
            "examples_skipped": summary.examples_skipped,
            "classifications_reembedded": summary.classifications_reembedded,
            "classifications_skipped": summary.classifications_skipped,
            "reclassify_pass_id": result.pass_id,
            "reclassify_status": result.status.value,
            "changed_count": result.changed_count,
        }

    return run


def _look_harder_handler(
    session: Session,
    config: Config,
):
    """
    Issue #390: Repair for one photo, with the open-vocabulary detector in
    place of YOLO. Cropping, embedding, and classification are unchanged.
    """

    def run(progress: JobProgressReporter) -> dict[str, object]:
        immich_asset_id = progress.job.target_immich_asset_id

        if not immich_asset_id:
            raise ValueError("Look harder job has no target photo")

        progress.message("Looking harder at this photo (this can take several minutes)")

        # The photo's owning account, same as the Repair endpoint
        # (get_photo_asset_repair_service) -- see AssetRepairService.account_id.
        account = resolve_asset_account(session, config, immich_asset_id)
        policy = AppSettingsService(session).policy()

        service = AssetRepairService(
            session,
            Downloader(_create_client(config, account), session, config.cache_dir),
            DetectionService(
                get_look_harder_detector(),
                session,
                config.cache_dir,
                CropWriter(config.crop_dir, config.crop_padding),
            ),
            ClassificationService(
                session,
                get_embedder(),
                IdentityClassifier(session, policy=policy),
                policy=policy,
            ),
            account_id=account.id,
            action="Look harder",
        )

        result = service.repair(immich_asset_id)

        if not result.succeeded:
            raise RuntimeError(result.message)

        if result.status == AssetStatus.REMOVED:
            message = result.message
        elif result.detections == 0:
            message = "Look harder found no dogs or cats in this photo."
        else:
            message = (
                f"Look harder found {result.dogs} dog(s) and {result.cats} cat(s); "
                f"{result.classified} classified."
            )

        progress.message(message)

        return {
            "detections": result.detections,
            "dogs": result.dogs,
            "cats": result.cats,
            "classified": result.classified,
        }

    return run


def _learn_handler(
    session: Session,
    options: dict,
):
    def run(progress: JobProgressReporter) -> dict[str, int]:
        identity_name = options.get("identity")
        directory = options.get("directory")
        species = Species(options.get("species", Species.DOG))

        if identity_name and directory:
            embedder = get_embedder()
            learner = Learner(
                embedder,
                session,
            )

            summary = learner.learn(
                identity_name,
                Path(directory),
                species=species,
            )

            progress.set(
                current=1,
                total=1,
                message=f"Learned {identity_name}",
            )

            return {
                "identities": 1,
                "imported": summary.imported,
            }

        reference_root = Path(options.get("reference_root", "references"))

        if not reference_root.exists():
            raise ValueError("reference directory not found")

        embedder = get_embedder()
        learner = Learner(
            embedder,
            session,
        )

        identities = [
            path for path in sorted(reference_root.iterdir()) if path.is_dir()
        ]

        progress.set(
            current=0,
            total=len(identities),
            message="Learning identities",
        )

        imported = 0

        for index, identity_dir in enumerate(identities, start=1):
            summary = learner.learn(
                identity_dir.name,
                identity_dir,
            )
            imported += summary.imported

            progress.set(
                current=index,
                message=f"Learned {identity_dir.name}",
            )

        return {
            "identities": len(identities),
            "imported": imported,
        }

    return run


def _sync_handler(
    session: Session,
    config: Config,
    options: dict,
):
    def run(progress: JobProgressReporter) -> dict[str, int]:
        progress.message("Synchronizing albums and tags")

        accounts = _accounts_for_job(session, config, progress)
        multi = len(accounts) > 1

        def sync_account(account: ResolvedAccount) -> dict[str, object]:
            client = _create_client(config, account)
            prefix = f"[{account.name}] " if multi else ""

            service = SyncService(
                session,
                AlbumService(client),
                policy=SyncPolicy(album_minimum_assets=config.album_min_photos),
                tags=TagService(client),
                account_id=account.id,
            )
            summary = service.sync(
                dry_run=options.get("dry_run", False),
            )

            total_assets = sum(item.assets for item in summary.identities)
            message = (
                f"Synchronized {len(summary.identities)} identities "
                f"({total_assets} asset(s))"
            )

            skipped = (
                summary.skipped_low_confidence
                + summary.skipped_unknown
                + summary.skipped_missing_asset
            )

            if skipped:
                # Issue #11: without this, a lower-than-expected album count
                # has no explanation anywhere the operator would see it.
                message += (
                    f"; skipped {skipped} classification(s) "
                    f"({summary.skipped_low_confidence} below confidence threshold, "
                    f"{summary.skipped_unknown} unidentified, "
                    f"{summary.skipped_missing_asset} missing asset data)"
                )

            permission_error = False

            if summary.failed_identities:
                # Issue #243: a single identity's bulk membership write can still fail (e.g. an
                # Immich timeout on a very large batch) without aborting the rest of the job --
                # that must stay visible here rather than only in the logs.
                failed_names = ", ".join(
                    f"{item.species}/{item.identity}"
                    for item in summary.failed_identities
                )
                message += f"; failed to sync {len(summary.failed_identities)} identity/ies ({failed_names})"

                permission_error = any(
                    item.permission_error for item in summary.failed_identities
                )

                if permission_error:
                    # Issue #259: Immich rejected the write with `no_permission` -- almost always a
                    # missing tag.asset/albumAsset.* grant on the API key, not a transient failure --
                    # so point straight at the exact permissions Sync needs instead of "see logs".
                    message += (
                        f"; this looks like a missing Immich API key permission -- see "
                        f"{IMMICH_PERMISSIONS_DOC_URL}"
                    )

            progress.message(f"{prefix}{message}")

            return {
                "identities": len(summary.identities),
                "skipped_low_confidence": summary.skipped_low_confidence,
                "skipped_unknown": summary.skipped_unknown,
                "skipped_missing_asset": summary.skipped_missing_asset,
                "failed_identities": len(summary.failed_identities),
                "permission_error": permission_error,
                "items": [
                    {
                        "identity": item.identity,
                        "assets": item.assets,
                    }
                    for item in summary.identities
                ],
            }

        results, failed = _run_for_each_account(
            accounts, progress, "Sync", sync_account
        )

        if not multi:
            return results[0]

        return _combine_sync_results(results, failed)

    return run


def _combine_sync_results(
    results: list[dict[str, object]],
    failed_accounts: int,
) -> dict[str, object]:
    """Total the per-account sync results into one job result."""

    return {
        "identities": sum(r["identities"] for r in results),
        "skipped_low_confidence": sum(r["skipped_low_confidence"] for r in results),
        "skipped_unknown": sum(r["skipped_unknown"] for r in results),
        "skipped_missing_asset": sum(r["skipped_missing_asset"] for r in results),
        "failed_identities": sum(r["failed_identities"] for r in results),
        "permission_error": any(r["permission_error"] for r in results),
        "items": [item for r in results for item in r["items"]],
        "failed_accounts": failed_accounts,
    }


def _full_pipeline_handler(
    session: Session,
    config: Config,
    options: dict,
):
    def run(progress: JobProgressReporter) -> dict[str, int]:
        policy = AppSettingsService(session).policy()
        progress_callback = options.get("progress_callback")

        accounts = _accounts_for_job(session, config, progress)
        multi = len(accounts) > 1

        def run_account(account: ResolvedAccount) -> PipelineSummary:
            client = _create_client(config, account)

            pipeline = PipelineService(
                Scanner(client, session, config.cache_dir, account_id=account.id),
                Downloader(client, session, config.cache_dir),
                DetectionService(
                    YOLODetector(config.yolo_model),
                    session,
                    config.cache_dir,
                    CropWriter(
                        config.crop_dir,
                        config.crop_padding,
                    ),
                ),
                ClassificationService(
                    session,
                    get_embedder(),
                    IdentityClassifier(session, policy=policy),
                    policy=policy,
                ),
            )

            prefix = f"[{account.name}] " if multi else ""

            def report(message: str) -> None:
                progress.message(f"{prefix}{message}")

                if progress_callback is not None:
                    progress_callback(message)

            def report_batch_progress(current: int, total: int) -> None:
                # Separate from report() above -- current/total drive the Jobs
                # page's progress bar, independent of (and in addition to) the
                # stage-label text messages, matching the existing
                # progress.set(current=, total=) pattern used by
                # _embed_handler/_learn_handler/ReclassifyService (issue #103
                # acceptance criterion: the UI should reflect batch-level
                # count/total, not only a stage-label message).
                progress.set(
                    current=current,
                    total=total,
                )

            return pipeline.run(
                progress=report,
                on_batch_progress=report_batch_progress,
                limit=options.get("limit"),
                force=options.get("force", False),
                should_cancel=progress.is_cancel_requested,
                account_id=account.id,
                incremental=not progress.job.full_scan,
            )

        summaries, failed = _run_for_each_account(
            accounts, progress, "Full pipeline", run_account
        )

        totals = {
            "scanned": sum(s.scanned for s in summaries),
            "downloaded": sum(s.downloaded for s in summaries),
            "detected": sum(s.detected for s in summaries),
            "classified": sum(s.classified for s in summaries),
        }

        return {**totals, "failed_accounts": failed}

    return run
