import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .enums import AssetStatus
from .immich import ImmichAsset, ImmichClient
from .models import Asset, CropIdentityRejection, EmbeddingExample, ScanWatermark

logger = logging.getLogger(__name__)

# Commit every this-many assets so a failure partway through a run (Immich
# hiccup, DB error, process kill) leaves fewer than this many already-
# processed assets to redo -- the next scan retries only the uncommitted
# remainder (issue #99).
BATCH_SIZE = 1000

# An incremental scan asks Immich for assets updated after the watermark
# minus this overlap, absorbing clock skew between this host and Immich.
# Re-seeing an already-known asset is idempotent, so a generous overlap is
# cheap (issue #440).
INCREMENTAL_OVERLAP = timedelta(minutes=10)


def mark_asset_removed(
    session: Session,
    asset: Asset,
    cache_dir: Path | None,
) -> None:
    """
    Move an asset deleted in Immich to the terminal AssetStatus.REMOVED and
    clean up its local files and derived rows. Shared by scan reconciliation
    (issue #194) and the per-photo Repair action (issue #370). The Asset row
    itself is kept (ADR-001), but its Detection, Crop, CropClassification,
    ReviewAction and PetOccurrence rows are deleted (issue #409): the photo no
    longer exists, so nothing derived from it (including its review history)
    should keep appearing in the Library or counts. Doesn't commit -- the
    caller decides the transaction boundary.
    """
    asset.status = AssetStatus.REMOVED

    if cache_dir is not None:
        asset.cache_path(cache_dir).unlink(missing_ok=True)

    for detection in list(asset.detections):
        crop = detection.crop

        if crop is not None:
            _maybe_delete_crop_file(session, crop.path)

            # No ORM cascade from Crop to its rejections (unlike the
            # classification), so clear them explicitly.
            session.execute(
                delete(CropIdentityRejection).where(
                    CropIdentityRejection.crop_id == crop.id
                )
            )

        # Cascades to the crop, its classification, review actions and pet
        # occurrence (see models.py).
        session.delete(detection)

    session.flush()


def _maybe_delete_crop_file(session: Session, crop_path: str) -> None:
    in_use = session.scalar(
        select(EmbeddingExample.id).where(
            EmbeddingExample.crop_path == crop_path,
        )
    )

    if in_use is not None:
        # Retained: still backing an active-learning reference example
        # (FR-5) -- deleting it here would silently degrade future
        # classification quality for other photos, not just destroy
        # this asset's own review history.
        return

    Path(crop_path).unlink(missing_ok=True)


class Scanner:
    def __init__(
        self,
        client: ImmichClient,
        session: Session,
        cache_dir: Path | None = None,
        account_id: int | None = None,
    ):
        self.client = client
        self.session = session
        self.cache_dir = cache_dir
        # Issue #346: which configured account's library `client` reaches.
        # Stamped onto every newly discovered Asset; an Asset already found
        # by immich_asset_id keeps whichever account first scanned it (see
        # _process_asset) rather than being reassigned, since the only way
        # that can differ is the same photo being visible to more than one
        # account (e.g. Immich partner sharing) -- an explicitly out-of-scope
        # case (docs/specs/multi-immich-account-sync.md's Non-goals).
        self.account_id = account_id
        # Whether the most recent scan() listed every asset -- False when
        # it ran incrementally from a watermark (issue #440).
        self.last_scan_was_full = True

    def scan(
        self,
        limit: int | None = None,
        force: bool = False,
        should_cancel: Callable[[], bool] | None = None,
        incremental: bool = False,
    ) -> int:
        """
        Discover new Immich assets.

        With `incremental`, list only assets Immich updated since this
        account's last successful scan (issue #440); falls back to a full
        listing when there's no watermark yet. Only a full listing
        reconciles assets deleted in Immich.

        Returns number of new assets.
        """

        # Taken before listing, so anything Immich changes while this scan
        # runs is still "after the watermark" for the next one.
        scan_started_at = datetime.now(UTC).replace(tzinfo=None)

        watermark = self._watermark() if incremental and limit is None else None

        if watermark is not None:
            updated_after = watermark.scan_started_at - INCREMENTAL_OVERLAP
            logger.info("Incremental scan: assets updated after %s UTC", updated_after)
            immich_assets = self.client.list_assets(updated_after=updated_after)
        else:
            if incremental and limit is None:
                logger.info("No scan watermark yet; running a full scan")

            immich_assets = self.client.list_assets()

        self.last_scan_was_full = watermark is None
        is_full_scan = limit is None and watermark is None

        if limit is not None:
            immich_assets = immich_assets[:limit]

        new_count = 0
        committed_new_count = 0
        since_commit = 0

        for immich_asset in immich_assets:
            if should_cancel and should_cancel():
                # Discard whatever's accumulated since the last commit --
                # only fully-committed batches are kept (issue #111).
                self.session.rollback()
                return committed_new_count

            try:
                new_count += self._process_asset(immich_asset, force)
                since_commit += 1

                if since_commit >= BATCH_SIZE:
                    self.session.commit()
                    committed_new_count = new_count
                    since_commit = 0
            except Exception as exc:
                self.session.rollback()
                logger.exception(
                    "Scan failed processing Immich asset %s after %d new/"
                    "updated asset(s) already committed this run",
                    immich_asset.id,
                    committed_new_count,
                )
                raise RuntimeError(
                    f"Scan failed processing Immich asset {immich_asset.id} "
                    f"after {committed_new_count} new/updated asset(s) "
                    f"committed this run: {exc}"
                ) from exc

        self.session.commit()

        # Only a full (unlimited) scan sees every asset Immich currently
        # has -- a --limit run's result set is a truncated sample, not "all
        # of Immich", so diffing it against state.db would wrongly mark
        # everything past the limit as deleted (issue #194).
        if is_full_scan:
            self._reconcile_removed(
                {immich_asset.id for immich_asset in immich_assets},
                should_cancel,
            )

        # A cancelled or limited scan didn't see everything it was asked
        # to, so it mustn't move the watermark past what it skipped.
        if limit is None and not (should_cancel and should_cancel()):
            self._save_watermark(scan_started_at)

        return new_count

    def _watermark(self) -> ScanWatermark | None:
        return self.session.scalar(
            select(ScanWatermark).where(
                ScanWatermark.account_id.is_(None)
                if self.account_id is None
                else ScanWatermark.account_id == self.account_id
            )
        )

    def _save_watermark(self, scan_started_at: datetime) -> None:
        watermark = self._watermark()

        if watermark is None:
            watermark = ScanWatermark(account_id=self.account_id)
            self.session.add(watermark)

        watermark.scan_started_at = scan_started_at
        self.session.commit()

    def _reconcile_removed(
        self,
        current_ids: set[str],
        should_cancel: Callable[[], bool] | None,
    ) -> int:
        """
        Assets state.db still considers active that this scan's full result
        set no longer contains -- i.e. deleted in Immich since the last
        scan. Moved to the terminal AssetStatus.REMOVED (FR-2) rather than
        hard-deleted, so review history/provenance referencing the row stay
        queryable; only the cached original and any crop files not backing
        an active-learning reference example (FR-5) are cleaned up from
        disk.

        Scoped to this scan's own account (issue #346) when one is set:
        `current_ids` only ever lists *this* account's assets, so without
        this filter, scanning Account A would see every other configured
        account's assets as "not in this scan's result" and incorrectly
        mark them removed -- deleting their cached files along with it.
        """
        query = select(Asset).where(Asset.status != AssetStatus.REMOVED)

        if self.account_id is not None:
            query = query.where(Asset.account_id == self.account_id)

        candidates = self.session.scalars(query).all()

        removed_count = 0
        since_commit = 0

        for asset in candidates:
            if asset.immich_asset_id in current_ids:
                continue

            if should_cancel and should_cancel():
                self.session.rollback()
                return removed_count

            mark_asset_removed(self.session, asset, self.cache_dir)
            removed_count += 1
            since_commit += 1

            if since_commit >= BATCH_SIZE:
                self.session.commit()
                since_commit = 0

        if since_commit:
            self.session.commit()

        if removed_count:
            logger.info(
                "Scan reconciled %d asset(s) deleted from Immich",
                removed_count,
            )

        return removed_count

    def _process_asset(
        self,
        immich_asset: ImmichAsset,
        force: bool,
    ) -> int:
        existing = self.session.scalar(
            select(Asset).where(Asset.immich_asset_id == immich_asset.id)
        )

        if existing:
            changed = 0

            if existing.status == AssetStatus.REMOVED:
                # Reappeared after being reconciled out (e.g. restored in
                # Immich). Its cache/crop files were already cleaned up, so
                # route it back through the pipeline from scratch rather
                # than leaving it stranded in a terminal state everything
                # else treats as gone for good.
                existing.checksum = immich_asset.checksum
                existing.extension = immich_asset.extension
                existing.status = AssetStatus.PENDING

                changed = 1
            elif force and existing.checksum != immich_asset.checksum:
                existing.checksum = immich_asset.checksum
                existing.extension = immich_asset.extension
                existing.status = AssetStatus.PENDING

                changed = 1

            # Location/people/favorite are refreshed every scan
            # regardless of checksum -- they can change in Immich (a
            # newly recognized person, a toggled favorite) without the
            # photo file itself changing, and this is already the same
            # response the scan just fetched (issue #94), not an extra
            # request.
            apply_immich_metadata(existing, immich_asset)

            return changed

        asset = Asset(
            immich_asset_id=immich_asset.id,
            checksum=immich_asset.checksum,
            extension=immich_asset.extension,
            captured_at=immich_asset.captured_at,
            account_id=self.account_id,
        )
        apply_immich_metadata(asset, immich_asset)

        self.session.add(asset)

        return 1


def apply_immich_metadata(asset: Asset, immich_asset: ImmichAsset) -> None:
    """
    Public (not scan-only) so AssetRepairService.repair() can reuse the same
    field mapping for its per-asset metadata refresh (issue #326) instead of
    duplicating it. Does not touch captured_at -- see repair()'s own
    docstring for why that stays a separate assignment there rather than
    folding into this shared helper.
    """
    asset.latitude = immich_asset.latitude
    asset.longitude = immich_asset.longitude
    asset.country = immich_asset.country
    asset.state = immich_asset.state
    asset.city = immich_asset.city
    asset.is_favorite = immich_asset.is_favorite
    asset.people = [
        {"id": person.id, "name": person.name} for person in immich_asset.people
    ]
    asset.exif_width = immich_asset.exif_width
    asset.exif_height = immich_asset.exif_height
    asset.exif_orientation = immich_asset.exif_orientation
    asset.metadata_synced_at = datetime.now(UTC).replace(tzinfo=None)
