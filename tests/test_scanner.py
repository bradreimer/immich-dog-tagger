import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from immich_dog_tagger.enums import AssetStatus
from immich_dog_tagger.immich import ImmichAsset, ImmichPerson
from immich_dog_tagger.models import Asset, ImmichAccount, ScanWatermark
from immich_dog_tagger.scanner import BATCH_SIZE, INCREMENTAL_OVERLAP, Scanner


class FakeImmich:
    def list_assets(self):
        return [
            ImmichAsset(
                id="abc123",
                filename="dog.jpg",
                checksum="xyz",
            )
        ]


def test_scanner_is_incremental(engine):
    with Session(engine) as session:
        scanner = Scanner(
            FakeImmich(),
            session,
        )

        assert scanner.scan() == 1
        assert scanner.scan() == 0

        asset = session.scalar(select(Asset))

        assert asset is not None
        assert asset.immich_asset_id == "abc123"
        assert asset.checksum == "xyz"


def test_scan_limit(engine):
    class FakeClient:
        def list_assets(self):
            return [
                ImmichAsset(
                    id="1",
                    filename="a.jpg",
                    checksum="aaa",
                ),
                ImmichAsset(
                    id="2",
                    filename="b.jpg",
                    checksum="bbb",
                ),
                ImmichAsset(
                    id="3",
                    filename="c.jpg",
                    checksum="ccc",
                ),
            ]

    with Session(engine) as session:
        scanner = Scanner(
            FakeClient(),
            session,
        )

        count = scanner.scan(limit=2)

        assert count == 2
        assert session.query(Asset).count() == 2


def test_scan_force_updates_existing(engine):
    class FakeClient:
        def list_assets(self):
            return [
                ImmichAsset(
                    id="asset-1",
                    filename="dog.jpg",
                    checksum="new-checksum",
                )
            ]

    with Session(engine) as session:
        session.add(
            Asset(
                immich_asset_id="asset-1",
                checksum="old-checksum",
                extension=".png",
            )
        )
        session.commit()

        scanner = Scanner(
            FakeClient(),
            session,
        )

        count = scanner.scan(force=True)

        assert count == 1

        asset = session.query(Asset).filter_by(immich_asset_id="asset-1").one()

        assert asset.checksum == "new-checksum"
        assert asset.status is AssetStatus.PENDING
        assert asset.extension == ".jpg"
        assert session.query(Asset).count() == 1


def test_scan_force_resets_changed_asset(engine):
    class FakeClient:
        def list_assets(self):
            return [
                ImmichAsset(
                    id="asset-1",
                    filename="dog.jpg",
                    checksum="new",
                )
            ]

    with Session(engine) as session:
        session.add(
            Asset(
                immich_asset_id="asset-1",
                checksum="old",
                extension=".jpg",
                status=AssetStatus.CLASSIFIED,
            )
        )
        session.commit()

        Scanner(
            FakeClient(),
            session,
        ).scan(force=True)

        asset = session.query(Asset).one()

        assert asset.checksum == "new"
        assert asset.status is AssetStatus.PENDING


def test_scan_force_preserves_status_when_checksum_unchanged(
    engine,
):
    class SameAssetClient:
        def list_assets(self):
            from immich_dog_tagger.immich import ImmichAsset

            return [
                ImmichAsset(
                    id="abc123",
                    filename="photo.jpg",
                    checksum="same-checksum",
                )
            ]

    with Session(engine) as session:
        asset = Asset(
            immich_asset_id="abc123",
            checksum="same-checksum",
            extension=".jpg",
            status=AssetStatus.DETECTED,
        )

        session.add(asset)
        session.commit()

        scanner = Scanner(
            SameAssetClient(),
            session,
        )

        result = scanner.scan(
            force=True,
        )

        assert result == 0

        session.refresh(asset)

        assert asset.checksum == "same-checksum"
        assert asset.status is AssetStatus.DETECTED


def test_scan_populates_immich_metadata_on_new_asset(engine):
    class FakeClient:
        def list_assets(self):
            return [
                ImmichAsset(
                    id="abc123",
                    filename="dog.jpg",
                    checksum="xyz",
                    city="Seattle",
                    country="United States",
                    is_favorite=True,
                    people=(ImmichPerson(id="p1", name="Brad"),),
                )
            ]

    with Session(engine) as session:
        Scanner(FakeClient(), session).scan()

        asset = session.scalar(select(Asset))

        assert asset.city == "Seattle"
        assert asset.country == "United States"
        assert asset.is_favorite is True
        assert asset.people == [{"id": "p1", "name": "Brad"}]
        assert asset.metadata_synced_at is not None


def test_scan_refreshes_immich_metadata_on_existing_asset(engine):
    class FakeClient:
        def list_assets(self):
            return [
                ImmichAsset(
                    id="abc123",
                    filename="dog.jpg",
                    checksum="xyz",
                    is_favorite=True,
                    people=(ImmichPerson(id="p1", name="Brad"),),
                )
            ]

    with Session(engine) as session:
        session.add(
            Asset(
                immich_asset_id="abc123",
                checksum="xyz",
                extension=".jpg",
                is_favorite=False,
            )
        )
        session.commit()

        # Same checksum, so this isn't a "new asset" -- but the favorite
        # flag/recognized people can change in Immich without the photo
        # file itself changing, so metadata still refreshes.
        Scanner(FakeClient(), session).scan()

        asset = session.scalar(select(Asset))

        assert asset.is_favorite is True
        assert asset.people == [{"id": "p1", "name": "Brad"}]


def test_scan_force_resets_status_when_checksum_changes(
    engine,
):
    class ChangedAssetClient:
        def list_assets(self):
            return [
                ImmichAsset(
                    id="abc123",
                    filename="photo.jpg",
                    checksum="new-checksum",
                )
            ]

    with Session(engine) as session:
        asset = Asset(
            immich_asset_id="abc123",
            checksum="old-checksum",
            extension=".jpg",
            status=AssetStatus.DETECTED,
        )

        session.add(asset)
        session.commit()

        scanner = Scanner(
            ChangedAssetClient(),
            session,
        )

        result = scanner.scan(
            force=True,
        )

        assert result == 1

        session.refresh(asset)

        assert asset.checksum == "new-checksum"
        assert asset.extension == ".jpg"
        assert asset.status is AssetStatus.PENDING


def test_scan_commits_in_batches_of_1000(engine):
    total = BATCH_SIZE + 500

    class FakeClient:
        def list_assets(self):
            return [
                ImmichAsset(
                    id=str(i),
                    filename=f"{i}.jpg",
                    checksum=str(i),
                )
                for i in range(total)
            ]

    with Session(engine) as session:
        scanner = Scanner(FakeClient(), session)

        commit_calls = []
        original_commit = session.commit

        def counting_commit():
            commit_calls.append(1)
            original_commit()

        session.commit = counting_commit

        count = scanner.scan()

        assert count == total
        # One commit at the BATCH_SIZE boundary, one final commit for the
        # remaining 500 -- proves the loop doesn't hold everything for a
        # single commit at the end -- plus one for the scan watermark
        # (issue #440).
        assert len(commit_calls) == 3
        assert session.query(Asset).count() == total


def test_scan_failure_leaves_only_prior_batches_committed(engine):
    # Regression test for issue #99: a failure partway through a run must
    # not discard batches already committed, so a retry only has to redo
    # what wasn't durable yet.
    total = BATCH_SIZE + 500
    fail_at = BATCH_SIZE + 200

    class FakeClient:
        def list_assets(self):
            return [
                ImmichAsset(
                    id=str(i),
                    filename=f"{i}.jpg",
                    checksum=str(i),
                )
                for i in range(total)
            ]

    class FlakyScanner(Scanner):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._calls = 0

        def _process_asset(self, immich_asset, force):
            self._calls += 1

            if self._calls == fail_at:
                raise RuntimeError("simulated failure")

            return super()._process_asset(immich_asset, force)

    with Session(engine) as session:
        scanner = FlakyScanner(FakeClient(), session)

        with pytest.raises(RuntimeError, match="simulated failure"):
            scanner.scan()

    with Session(engine) as verify_session:
        # Only the first full batch (1000) was committed; the failure at
        # 1200 happened inside the still-uncommitted second batch, which
        # was rolled back in full.
        assert verify_session.query(Asset).count() == BATCH_SIZE


def test_scan_honors_should_cancel_and_keeps_only_committed_batches(engine):
    # Issue #111: cancellation reuses the same commit checkpoint as a
    # crash-safety failure would -- whatever's committed through the last
    # full batch stays, whatever's since accumulated is rolled back.
    total = 2 * BATCH_SIZE
    cancel_at = BATCH_SIZE + max(1, BATCH_SIZE // 2)

    class FakeClient:
        def list_assets(self):
            return [
                ImmichAsset(
                    id=str(i),
                    filename=f"{i}.jpg",
                    checksum=str(i),
                )
                for i in range(total)
            ]

    with Session(engine) as session:
        scanner = Scanner(FakeClient(), session)

        calls = {"count": 0}

        def should_cancel():
            calls["count"] += 1
            return calls["count"] > cancel_at

        count = scanner.scan(should_cancel=should_cancel)

        # Only the first full batch's worth was returned/committed -- the
        # partial second batch (in progress when cancellation was noticed)
        # is discarded, not counted.
        assert count == BATCH_SIZE

    with Session(engine) as verify_session:
        assert verify_session.query(Asset).count() == BATCH_SIZE


def test_scan_reconciles_asset_deleted_from_immich(engine, tmp_path):
    class EmptyClient:
        def list_assets(self):
            return []

    with Session(engine) as session:
        cache_dir = tmp_path / "cache"
        cache_dir.mkdir()
        cache_file = cache_dir / "gone123.jpg"
        cache_file.write_bytes(b"data")

        session.add(
            Asset(
                immich_asset_id="gone123",
                checksum="xyz",
                extension=".jpg",
                status=AssetStatus.DOWNLOADED,
            )
        )
        session.commit()

        Scanner(EmptyClient(), session, cache_dir).scan()

        asset = session.query(Asset).filter_by(immich_asset_id="gone123").one()

        assert asset.status is AssetStatus.REMOVED
        assert not cache_file.exists()


def test_scan_retains_crop_backing_active_embedding_example(engine, tmp_path):
    from immich_dog_tagger.enums import EmbeddingSources
    from immich_dog_tagger.models import Crop, Detection, EmbeddingExample, Identity

    class EmptyClient:
        def list_assets(self):
            return []

    with Session(engine) as session:
        crop_dir = tmp_path / "crops"
        crop_dir.mkdir()
        in_use_crop_path = crop_dir / "in_use.jpg"
        in_use_crop_path.write_bytes(b"data")
        orphan_crop_path = crop_dir / "orphan.jpg"
        orphan_crop_path.write_bytes(b"data")

        asset = Asset(
            immich_asset_id="asset-1",
            checksum="xyz",
            extension=".jpg",
            status=AssetStatus.CLASSIFIED,
        )
        session.add(asset)
        session.flush()

        detection = Detection(
            asset_id=asset.id,
            label="dog",
            confidence=0.9,
            x1=0,
            y1=0,
            x2=1,
            y2=1,
        )
        session.add(detection)
        session.flush()

        session.add(Crop(detection_id=detection.id, path=str(in_use_crop_path)))

        other_asset = Asset(
            immich_asset_id="asset-2",
            checksum="abc",
            extension=".jpg",
            status=AssetStatus.CLASSIFIED,
        )
        session.add(other_asset)
        session.flush()

        other_detection = Detection(
            asset_id=other_asset.id,
            label="dog",
            confidence=0.9,
            x1=0,
            y1=0,
            x2=1,
            y2=1,
        )
        session.add(other_detection)
        session.flush()

        session.add(Crop(detection_id=other_detection.id, path=str(orphan_crop_path)))

        identity = Identity(name="Fibs")
        session.add(identity)
        session.flush()

        session.add(
            EmbeddingExample(
                identity_id=identity.id,
                crop_path=str(in_use_crop_path),
                embedding=b"123",
                source=EmbeddingSources.BOOTSTRAP,
            )
        )
        session.commit()

        Scanner(EmptyClient(), session, tmp_path / "cache").scan()

        assert in_use_crop_path.exists()
        assert not orphan_crop_path.exists()

        # Issue #409: the removed photos' Crop rows are deleted either way;
        # only the in-use crop *file* is retained for its embedding example.
        assert session.query(Crop).count() == 0
        assert session.query(EmbeddingExample).count() == 1


def test_scan_undeletes_asset_that_reappears(engine, tmp_path):
    class FakeClient:
        def list_assets(self):
            return [
                ImmichAsset(
                    id="back-again",
                    filename="dog.jpg",
                    checksum="xyz",
                )
            ]

    with Session(engine) as session:
        session.add(
            Asset(
                immich_asset_id="back-again",
                checksum="xyz",
                extension=".jpg",
                status=AssetStatus.REMOVED,
            )
        )
        session.commit()

        Scanner(FakeClient(), session).scan()

        asset = session.query(Asset).filter_by(immich_asset_id="back-again").one()

        assert asset.status is AssetStatus.PENDING


def test_scan_with_limit_does_not_reconcile(engine, tmp_path):
    # A --limit scan's result set is a truncated sample, not "everything
    # currently in Immich" -- it must never be diffed against state.db to
    # avoid falsely marking untouched assets as deleted.
    class FakeClient:
        def list_assets(self):
            return [
                ImmichAsset(id="1", filename="a.jpg", checksum="a"),
            ]

    with Session(engine) as session:
        session.add(
            Asset(
                immich_asset_id="untouched",
                checksum="z",
                extension=".jpg",
                status=AssetStatus.DOWNLOADED,
            )
        )
        session.commit()

        Scanner(FakeClient(), session).scan(limit=1)

        asset = session.query(Asset).filter_by(immich_asset_id="untouched").one()

        assert asset.status is AssetStatus.DOWNLOADED


def test_scanner_stamps_new_assets_with_the_scanning_account(engine):
    class FakeClient:
        def list_assets(self):
            return [ImmichAsset(id="a1", filename="a.jpg", checksum="a")]

    with Session(engine) as session:
        account = ImmichAccount(name="alice")
        session.add(account)
        session.flush()

        Scanner(FakeClient(), session, account_id=account.id).scan()

        asset = session.query(Asset).filter_by(immich_asset_id="a1").one()
        assert asset.account_id == account.id


def test_scanner_full_scan_does_not_reconcile_other_accounts_assets(engine):
    """
    Issue #346: a full (unlimited) scan's removal-reconciliation must only
    consider *this account's* assets -- scanning Account A must never mark
    Account B's assets REMOVED just because they don't appear in A's own
    Immich asset listing.
    """

    class EmptyClient:
        def list_assets(self):
            return []

    with Session(engine) as session:
        alice = ImmichAccount(name="alice")
        bob = ImmichAccount(name="bob")
        session.add_all([alice, bob])
        session.flush()

        session.add(
            Asset(
                immich_asset_id="bob-asset",
                checksum="b",
                extension=".jpg",
                account=bob,
                status=AssetStatus.PENDING,
            )
        )
        session.commit()

        # Alice's own full scan returns nothing -- if this incorrectly swept
        # every account's assets, bob's untouched asset would be marked
        # REMOVED even though alice's scan says nothing about bob's library.
        Scanner(EmptyClient(), session, account_id=alice.id).scan()

        bob_asset = session.query(Asset).filter_by(immich_asset_id="bob-asset").one()
        assert bob_asset.status is AssetStatus.PENDING


class RecordingImmich:
    """Records each list_assets call's `updated_after` (issue #440)."""

    def __init__(self, assets):
        self.assets = assets
        self.calls = []

    def list_assets(self, updated_after=None):
        self.calls.append(updated_after)
        return list(self.assets)


def _asset(asset_id):
    return ImmichAsset(id=asset_id, filename=f"{asset_id}.jpg", checksum=asset_id)


def test_incremental_scan_without_watermark_runs_full_and_saves_one(engine):
    client = RecordingImmich([_asset("a")])

    with Session(engine) as session:
        scanner = Scanner(client, session)

        assert scanner.scan(incremental=True) == 1
        assert client.calls == [None]
        assert scanner.last_scan_was_full is True
        assert session.scalar(select(ScanWatermark)) is not None


def test_incremental_scan_lists_only_assets_updated_since_watermark(engine):
    client = RecordingImmich([_asset("a")])

    with Session(engine) as session:
        scanner = Scanner(client, session)
        scanner.scan()

        first_watermark = session.scalar(select(ScanWatermark)).scan_started_at

        scanner.scan(incremental=True)

        assert client.calls[1] == first_watermark - INCREMENTAL_OVERLAP
        assert scanner.last_scan_was_full is False
        assert session.scalar(select(ScanWatermark)).scan_started_at >= first_watermark


def test_incremental_scan_never_marks_assets_removed(engine):
    client = RecordingImmich([_asset("a"), _asset("b")])

    with Session(engine) as session:
        scanner = Scanner(client, session)
        scanner.scan()

        # Only "a" changed since the last scan -- "b" is unchanged, not deleted.
        client.assets = [_asset("a")]
        scanner.scan(incremental=True)

        statuses = {
            asset.immich_asset_id: asset.status
            for asset in session.scalars(select(Asset))
        }
        assert statuses["b"] is not AssetStatus.REMOVED


def test_full_scan_still_reconciles_removed_assets(engine):
    client = RecordingImmich([_asset("a"), _asset("b")])

    with Session(engine) as session:
        scanner = Scanner(client, session)
        scanner.scan()

        client.assets = [_asset("a")]
        scanner.scan(incremental=False)

        removed = session.scalar(select(Asset).where(Asset.immich_asset_id == "b"))
        assert removed.status is AssetStatus.REMOVED


def test_limited_scan_does_not_save_watermark(engine):
    with Session(engine) as session:
        Scanner(RecordingImmich([_asset("a")]), session).scan(limit=1)

        assert session.scalar(select(ScanWatermark)) is None


def test_cancelled_scan_does_not_advance_watermark(engine):
    client = RecordingImmich([_asset("a")])

    with Session(engine) as session:
        scanner = Scanner(client, session)
        scanner.scan()
        before = session.scalar(select(ScanWatermark)).scan_started_at

        scanner.scan(incremental=True, should_cancel=lambda: True)

        assert session.scalar(select(ScanWatermark)).scan_started_at == before


def test_watermarks_are_kept_per_account(engine):
    with Session(engine) as session:
        alice = ImmichAccount(name="alice")
        bob = ImmichAccount(name="bob")
        session.add_all([alice, bob])
        session.commit()

        Scanner(RecordingImmich([_asset("a")]), session, account_id=alice.id).scan()

        bob_client = RecordingImmich([_asset("b")])
        Scanner(bob_client, session, account_id=bob.id).scan(incremental=True)

        # Alice's watermark doesn't make Bob's first scan incremental.
        assert bob_client.calls == [None]
        assert {w.account_id for w in session.scalars(select(ScanWatermark))} == {
            alice.id,
            bob.id,
        }
