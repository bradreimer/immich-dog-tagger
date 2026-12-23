"""
Service coverage for cluster recommendations and cluster approval
(issue #141).
"""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime

import numpy as np
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from immich_dog_tagger.embeddings import blob_to_embedding, embedding_to_blob
from immich_dog_tagger.enums import (
    AssetStatus,
    ClassificationSources,
    ClusterSort,
    EmbeddingSources,
    ReviewActions,
    Species,
)
from immich_dog_tagger.models import (
    Asset,
    Crop,
    CropClassification,
    CropIdentityRejection,
    Detection,
    EmbeddingExample,
    Identity,
    PetOccurrence,
    ReviewAction,
)
from immich_dog_tagger.policy import ClassifierPolicy
from immich_dog_tagger.services.clusters import (
    ClusterApprovalService,
    ConfirmedClusterService,
    RecommendationClusterService,
)
from immich_dog_tagger.services.correction import ClassificationCorrectionService
from immich_dog_tagger.services.learner import Learner


class FakeEmbedder:
    """Every crop path embeds to a fixed vector, so learning is deterministic."""

    MODEL_ID = "fake:test"

    def __init__(self, vector=(1.0, 0.0, 0.0)):
        self.vector = np.array(vector, dtype=np.float32)
        self.calls = 0

    def embed(self, path):
        self.calls += 1
        return self.vector


class ExplodingEmbedder(FakeEmbedder):
    """Fails once a given number of crops have been learned."""

    def __init__(self, fail_after: int):
        super().__init__()
        self.fail_after = fail_after

    def embed(self, path):
        if self.calls >= self.fail_after:
            raise RuntimeError("embedder exploded")

        return super().embed(path)


class ExplodingCorrectionService(ClassificationCorrectionService):
    """Fails once a given number of photos have been corrected."""

    def __init__(self, *args, fail_after: int, **kwargs):
        super().__init__(*args, **kwargs)
        self.remaining = fail_after

    def correct(self, *args, **kwargs):
        if self.remaining == 0:
            raise RuntimeError("correction exploded")

        self.remaining -= 1
        return super().correct(*args, **kwargs)


def _identity(session, name="Fibs", species=Species.DOG) -> Identity:
    identity = Identity(name=name, species=species)
    session.add(identity)
    session.flush()

    return identity


def _classification(
    session,
    *,
    path: str,
    identity: str | None = "Fibs",
    confidence: float = 0.75,
    species: Species = Species.DOG,
    embedding: list[float] | None = (1.0, 0.0, 0.0),
    embedding_model: str | None = None,
    candidates: list[dict] | None = None,
    captured_at: datetime | None = None,
    reviewed: bool = False,
) -> CropClassification:
    asset = Asset(
        immich_asset_id=f"asset-{path}",
        extension=".jpg",
        captured_at=captured_at,
    )
    detection = Detection(
        asset=asset,
        label=species.value,
        confidence=0.9,
        x1=0,
        y1=0,
        x2=1,
        y2=1,
    )
    crop = Crop(detection=detection, path=path, species=species)

    session.add(crop)
    session.flush()

    classification = CropClassification(
        crop=crop,
        identity=identity,
        confidence=confidence,
        candidates=candidates or [],
        embedding=(
            embedding_to_blob(np.array(embedding, dtype=np.float32))
            if embedding is not None
            else None
        ),
        embedding_model=embedding_model,
    )

    session.add(classification)
    session.flush()

    if reviewed:
        session.add(
            ReviewAction(
                classification_id=classification.id,
                action=ReviewActions.CORRECT,
                identity=identity,
            )
        )

    session.commit()

    return classification


def _approval_service(session, embedder=None) -> ClusterApprovalService:
    correction = ClassificationCorrectionService(
        session=session,
        learner=Learner(embedder=embedder or FakeEmbedder(), session=session),
    )

    return ClusterApprovalService(session, correction)


def test_clusters_group_similar_crops_and_separate_dissimilar_ones(engine):
    with Session(engine) as session:
        _identity(session)

        _classification(session, path="a.jpg", embedding=[1.0, 0.0, 0.0])
        _classification(session, path="b.jpg", embedding=[0.99, 0.05, 0.0])
        _classification(session, path="c.jpg", embedding=[0.0, 1.0, 0.0])

        proposal = RecommendationClusterService(session).clusters(
            identity="Fibs",
            species=Species.DOG,
        )

        assert [cluster.size for cluster in proposal.clusters] == [2, 1]
        assert proposal.candidate_count == 3
        assert proposal.clustered_count == 3
        assert proposal.excluded == []
        assert proposal.truncated is False

        paths = {member.path.name for member in proposal.clusters[0].members}
        assert paths == {"a.jpg", "b.jpg"}


def test_cluster_reports_representative_counts_and_ranges(engine):
    with Session(engine) as session:
        _identity(session)

        earliest = datetime(2024, 5, 1, tzinfo=UTC)
        latest = datetime(2026, 2, 3, tzinfo=UTC)

        first = _classification(
            session,
            path="a.jpg",
            confidence=0.72,
            captured_at=earliest,
        )
        _classification(
            session,
            path="b.jpg",
            confidence=0.91,
            captured_at=latest,
        )

        proposal = RecommendationClusterService(session).clusters(
            identity="Fibs",
            species=Species.DOG,
        )

        cluster = proposal.clusters[0]

        assert cluster.size == 2
        assert cluster.id == first.id
        assert cluster.representative.classification_id in {
            member.classification_id for member in cluster.members
        }
        assert cluster.min_similarity == pytest.approx(0.72)
        assert cluster.max_similarity == pytest.approx(0.91)
        # SQLite stores naive datetimes, so compare on the wall clock it kept.
        assert cluster.earliest_captured_at == earliest.replace(tzinfo=None)
        assert cluster.latest_captured_at == latest.replace(tzinfo=None)


def test_default_sort_is_confidence_descending(engine):
    """Issue #143: approve the surest group first, with no sort requested."""
    with Session(engine) as session:
        _identity(session)

        low = _classification(session, path="low.jpg", confidence=0.55)
        high = _classification(session, path="high.jpg", confidence=0.95)

        proposal = RecommendationClusterService(session).clusters(
            identity="Fibs",
            species=Species.DOG,
        )

        assert proposal.sort == ClusterSort.CONFIDENCE_DESC
        assert [
            member.classification_id for member in proposal.clusters[0].members
        ] == [high.id, low.id]


@pytest.mark.parametrize(
    "sort,expected",
    [
        (ClusterSort.CONFIDENCE_ASC, ["low.jpg", "mid.jpg", "high.jpg"]),
        (ClusterSort.CONFIDENCE_DESC, ["high.jpg", "mid.jpg", "low.jpg"]),
    ],
)
def test_members_sort_by_confidence(engine, sort, expected):
    with Session(engine) as session:
        _identity(session)

        _classification(session, path="mid.jpg", confidence=0.70)
        _classification(session, path="low.jpg", confidence=0.55)
        _classification(session, path="high.jpg", confidence=0.90)

        proposal = RecommendationClusterService(session).clusters(
            identity="Fibs",
            species=Species.DOG,
            sort=sort,
        )

        assert proposal.sort == sort
        assert [member.path.name for member in proposal.clusters[0].members] == expected


@pytest.mark.parametrize(
    "sort,expected",
    [
        (ClusterSort.CAPTURED_ASC, ["early.jpg", "late.jpg", "undated.jpg"]),
        (ClusterSort.CAPTURED_DESC, ["late.jpg", "early.jpg", "undated.jpg"]),
    ],
)
def test_members_sort_by_capture_date_with_nulls_last(engine, sort, expected):
    with Session(engine) as session:
        _identity(session)

        _classification(
            session,
            path="undated.jpg",
            captured_at=None,
        )
        _classification(
            session,
            path="early.jpg",
            captured_at=datetime(2024, 1, 1, tzinfo=UTC),
        )
        _classification(
            session,
            path="late.jpg",
            captured_at=datetime(2026, 1, 1, tzinfo=UTC),
        )

        proposal = RecommendationClusterService(session).clusters(
            identity="Fibs",
            species=Species.DOG,
            sort=sort,
        )

        assert [member.path.name for member in proposal.clusters[0].members] == expected


def test_members_with_tied_values_break_ties_by_id_and_stay_stable(engine):
    with Session(engine) as session:
        _identity(session)

        same_date = datetime(2025, 6, 1, tzinfo=UTC)

        first = _classification(
            session, path="a.jpg", confidence=0.80, captured_at=same_date
        )
        second = _classification(
            session, path="b.jpg", confidence=0.80, captured_at=same_date
        )
        third = _classification(
            session, path="c.jpg", confidence=0.80, captured_at=same_date
        )

        service = RecommendationClusterService(session)

        for sort in ClusterSort:
            first_call = service.clusters(
                identity="Fibs",
                species=Species.DOG,
                sort=sort,
            )
            second_call = service.clusters(
                identity="Fibs",
                species=Species.DOG,
                sort=sort,
            )

            order_1 = [m.classification_id for m in first_call.clusters[0].members]
            order_2 = [m.classification_id for m in second_call.clusters[0].members]

            # Equal confidences and equal dates never reorder between two
            # identical requests, and the tiebreak is ascending id.
            assert order_1 == order_2 == [first.id, second.id, third.id]


def test_clusters_sort_by_capture_date_with_nulls_last(engine):
    """
    Cluster-level date key: the cluster's earliest member for ascending, its
    latest for descending. A cluster with no dated members at all sorts last
    under both directions.
    """
    with Session(engine) as session:
        _identity(session)

        _classification(
            session,
            path="undated.jpg",
            embedding=[0.0, 0.0, 1.0],
            captured_at=None,
        )
        _classification(
            session,
            path="early.jpg",
            embedding=[1.0, 0.0, 0.0],
            captured_at=datetime(2024, 1, 1, tzinfo=UTC),
        )
        _classification(
            session,
            path="late.jpg",
            embedding=[0.0, 1.0, 0.0],
            captured_at=datetime(2026, 1, 1, tzinfo=UTC),
        )

        service = RecommendationClusterService(session)

        ascending = service.clusters(
            identity="Fibs", species=Species.DOG, sort=ClusterSort.CAPTURED_ASC
        )
        descending = service.clusters(
            identity="Fibs", species=Species.DOG, sort=ClusterSort.CAPTURED_DESC
        )

        def leader(proposal):
            return [cluster.members[0].path.name for cluster in proposal.clusters]

        assert leader(ascending) == ["early.jpg", "late.jpg", "undated.jpg"]
        assert leader(descending) == ["late.jpg", "early.jpg", "undated.jpg"]


def test_clusters_sort_by_confidence(engine):
    """
    Cluster-level confidence key: the cluster's strongest member for
    descending, its weakest for ascending -- so descending really does
    surface the surest group first.
    """
    with Session(engine) as session:
        _identity(session)

        _classification(
            session, path="weak.jpg", embedding=[0.0, 0.0, 1.0], confidence=0.55
        )
        _classification(
            session, path="strong.jpg", embedding=[1.0, 0.0, 0.0], confidence=0.95
        )
        _classification(
            session, path="mid.jpg", embedding=[0.0, 1.0, 0.0], confidence=0.75
        )

        service = RecommendationClusterService(session)

        descending = service.clusters(
            identity="Fibs", species=Species.DOG, sort=ClusterSort.CONFIDENCE_DESC
        )
        ascending = service.clusters(
            identity="Fibs", species=Species.DOG, sort=ClusterSort.CONFIDENCE_ASC
        )

        def leader(proposal):
            return [cluster.members[0].path.name for cluster in proposal.clusters]

        assert leader(descending) == ["strong.jpg", "mid.jpg", "weak.jpg"]
        assert leader(ascending) == ["weak.jpg", "mid.jpg", "strong.jpg"]


def test_sort_never_changes_pool_membership_or_clustering(engine):
    """
    `sort` only reorders the response; it must never change which
    candidates are pooled, how they group, or write anything.
    """
    with Session(engine) as session:
        _identity(session)

        _classification(session, path="a.jpg", embedding=[1.0, 0.0, 0.0])
        _classification(session, path="b.jpg", embedding=[0.99, 0.05, 0.0])
        _classification(session, path="c.jpg", embedding=[0.0, 1.0, 0.0])

        service = RecommendationClusterService(session)

        by_sort = {
            sort: service.clusters(identity="Fibs", species=Species.DOG, sort=sort)
            for sort in ClusterSort
        }

        candidate_counts = {p.candidate_count for p in by_sort.values()}
        clustered_counts = {p.clustered_count for p in by_sort.values()}
        member_sets = {
            frozenset(m.classification_id for c in p.clusters for m in c.members)
            for p in by_sort.values()
        }

        assert candidate_counts == {3}
        assert clustered_counts == {3}
        assert len(member_sets) == 1


def test_pool_includes_crops_where_the_pet_is_only_a_candidate(engine):
    with Session(engine) as session:
        _identity(session)

        _classification(
            session,
            path="runner-up.jpg",
            identity="Hermann",
            confidence=0.62,
            candidates=[
                {"identity": "Hermann", "similarity": 0.62},
                {"identity": "Fibs", "similarity": 0.58},
            ],
        )

        proposal = RecommendationClusterService(session).clusters(
            identity="Fibs",
            species=Species.DOG,
        )

        assert proposal.candidate_count == 1
        # The similarity reported is Fibs' own, not the top candidate's --
        # reporting 0.62 here would overstate the case for Fibs.
        assert proposal.clusters[0].min_similarity == pytest.approx(0.58)


def test_pool_excludes_reviewed_other_species_and_unrelated_crops(engine):
    with Session(engine) as session:
        _identity(session)
        _identity(session, name="Fibs", species=Species.CAT)

        _classification(session, path="pending.jpg")
        _classification(session, path="reviewed.jpg", reviewed=True)
        _classification(session, path="cat.jpg", species=Species.CAT)
        _classification(session, path="other.jpg", identity="Hermann")
        _classification(session, path="unknown.jpg", identity=None, confidence=-1.0)

        proposal = RecommendationClusterService(session).clusters(
            identity="Fibs",
            species=Species.DOG,
        )

        members = {
            member.path.name
            for cluster in proposal.clusters
            for member in cluster.members
        }

        assert members == {"pending.jpg"}


def test_pool_excludes_a_crop_rejected_for_this_identity_but_not_others(engine):
    """
    Issue #144's exclusion still has to be identity-specific after the
    per-species pool cache (issue #334): a crop rejected as Fibs must stay
    out of Fibs's pool but still show up in Hermann's.
    """
    with Session(engine) as session:
        _identity(session)
        _identity(session, name="Hermann")

        rejected = _classification(
            session,
            path="rejected.jpg",
            identity="Fibs",
            candidates=[
                {"identity": "Fibs", "similarity": 0.75},
                {"identity": "Hermann", "similarity": 0.60},
            ],
        )
        session.add(CropIdentityRejection(crop_id=rejected.crop_id, identity="Fibs"))
        session.commit()

        service = RecommendationClusterService(session)

        fibs = service.clusters(identity="Fibs", species=Species.DOG)
        hermann = service.clusters(identity="Hermann", species=Species.DOG)

        assert fibs.candidate_count == 0
        assert hermann.candidate_count == 1


def test_clusters_in_pool_matches_clusters_for_the_same_identity(engine):
    """
    `clusters_in_pool()` (issue #334) has to agree with `clusters()` on
    membership for the identity it slices out of a `PendingPool` -- it is a
    faster route to the same answer, not a different rule.
    """
    with Session(engine) as session:
        _identity(session, name="Fibs")
        _identity(session, name="Hermann")

        _classification(
            session,
            path="a.jpg",
            identity="Fibs",
            candidates=[{"identity": "Hermann", "similarity": 0.6}],
        )
        _classification(session, path="b.jpg", identity="Fibs")
        _classification(session, path="c.jpg", identity="Hermann")

        service = RecommendationClusterService(session)

        for identity in ("Fibs", "Hermann"):
            direct = service.clusters(identity=identity, species=Species.DOG)
            pool = service.pending_pool(Species.DOG)
            pooled = service.clusters_in_pool(
                identity=identity, species=Species.DOG, pool=pool
            )

            assert pooled.candidate_count == direct.candidate_count
            assert {
                member.classification_id
                for cluster in pooled.clusters
                for member in cluster.members
            } == {
                member.classification_id
                for cluster in direct.clusters
                for member in cluster.members
            }


def test_clusters_in_pool_excludes_a_crop_rejected_for_this_identity_but_not_others(
    engine,
):
    """The pooled path re-derives issue #144's rejection exclusion in
    Python instead of SQL -- has to keep it identity-specific too."""
    with Session(engine) as session:
        _identity(session)
        _identity(session, name="Hermann")

        rejected = _classification(
            session,
            path="rejected.jpg",
            identity="Fibs",
            candidates=[
                {"identity": "Fibs", "similarity": 0.75},
                {"identity": "Hermann", "similarity": 0.60},
            ],
        )
        session.add(CropIdentityRejection(crop_id=rejected.crop_id, identity="Fibs"))
        session.commit()

        service = RecommendationClusterService(session)
        pool = service.pending_pool(Species.DOG)

        fibs = service.clusters_in_pool(identity="Fibs", species=Species.DOG, pool=pool)
        hermann = service.clusters_in_pool(
            identity="Hermann", species=Species.DOG, pool=pool
        )

        assert fibs.candidate_count == 0
        assert hermann.candidate_count == 1


def test_pending_pool_excludes_confidently_classified_unreviewed_rows(engine):
    """
    Issue #341: a classification with no `ReviewAction` yet but confidence
    at or above the policy's `confident_threshold` doesn't need a human
    decision -- `ReviewQueryService.active_review()` already excludes it
    from Queue mode, so `pending_pool()` (Grouped mode's pool) must exclude
    it too, or it would keep reappearing in a group with no way to settle
    it short of an explicit approval.
    """
    with Session(engine) as session:
        _identity(session)

        confident = _classification(
            session, path="confident.jpg", confidence=0.95, embedding=[1.0, 0.0, 0.0]
        )
        needs_review = _classification(
            session,
            path="needs-review.jpg",
            confidence=0.5,
            embedding=[0.99, 0.05, 0.0],
        )

        service = RecommendationClusterService(session)
        pool = service.pending_pool(Species.DOG)

        ids = {row.id for row in pool.rows}
        assert needs_review.id in ids
        assert confident.id not in ids


def test_pool_excludes_photos_removed_from_immich(engine):
    """
    Issue #375: a photo deleted in Immich and reconciled to REMOVED is
    already excluded from Queue mode, and `GET /crops/{id}` 404s its image.
    Both the per-pet pool and Grouped mode's shared pool must exclude it
    too, or Grouped Review shows broken images.
    """
    with Session(engine) as session:
        _identity(session)

        kept = _classification(session, path="kept.jpg", embedding=[1.0, 0.0, 0.0])
        removed = _classification(
            session, path="removed.jpg", embedding=[0.99, 0.05, 0.0]
        )
        removed.crop.detection.asset.status = AssetStatus.REMOVED
        session.commit()

        service = RecommendationClusterService(session)

        pool_ids = {row.id for row in service.pending_pool(Species.DOG).rows}
        assert pool_ids == {kept.id}

        proposal = service.clusters(identity="Fibs", species=Species.DOG)
        member_ids = {
            member.classification_id
            for cluster in proposal.clusters
            for member in cluster.members
        }
        assert member_ids == {kept.id}


def test_pending_pool_confidence_filter_uses_the_configured_policy(engine):
    """The threshold above is the *policy's*, not a hardcoded literal --
    passing a stricter policy pools more, a looser one pools less."""
    with Session(engine) as session:
        _identity(session)

        classification = _classification(
            session, path="a.jpg", confidence=0.85, embedding=[1.0, 0.0, 0.0]
        )

        default_pool = RecommendationClusterService(session).pending_pool(Species.DOG)
        assert classification.id not in {row.id for row in default_pool.rows}

        lenient_policy = ClassifierPolicy(confident_threshold=0.9)
        lenient_pool = RecommendationClusterService(
            session, policy=lenient_policy
        ).pending_pool(Species.DOG)
        assert classification.id in {row.id for row in lenient_pool.rows}


def test_clustering_writes_nothing(engine):
    with Session(engine) as session:
        _identity(session)

        _classification(session, path="a.jpg")
        _classification(session, path="b.jpg", embedding=[0.0, 1.0, 0.0])

        service = RecommendationClusterService(session)

        def snapshot():
            return {
                "classifications": session.scalars(
                    select(CropClassification.id, CropClassification.identity)
                ).all(),
                "confidences": session.scalars(
                    select(CropClassification.confidence)
                ).all(),
                "review_actions": session.scalar(
                    select(func.count()).select_from(ReviewAction)
                ),
                "examples": session.scalar(
                    select(func.count()).select_from(EmbeddingExample)
                ),
                "occurrences": session.scalar(
                    select(func.count()).select_from(PetOccurrence)
                ),
            }

        before = snapshot()

        first = service.clusters(identity="Fibs", species=Species.DOG)
        second = service.clusters(identity="Fibs", species=Species.DOG)

        assert snapshot() == before
        assert [cluster.id for cluster in first.clusters] == [
            cluster.id for cluster in second.clusters
        ]
        assert [
            [member.classification_id for member in cluster.members]
            for cluster in first.clusters
        ] == [
            [member.classification_id for member in cluster.members]
            for cluster in second.clusters
        ]


def test_crops_without_an_embedding_are_excluded_not_crashed_on(engine):
    with Session(engine) as session:
        _identity(session)

        clustered = _classification(session, path="a.jpg")
        missing = _classification(session, path="legacy.jpg", embedding=None)

        proposal = RecommendationClusterService(session).clusters(
            identity="Fibs",
            species=Species.DOG,
        )

        assert proposal.candidate_count == 2
        assert proposal.clustered_count == 1
        assert proposal.clusters[0].members[0].classification_id == clustered.id
        assert [
            (excluded.classification_id, excluded.reason)
            for excluded in proposal.excluded
        ] == [(missing.id, "no-embedding")]


def test_pool_is_capped_and_reports_truncation(engine):
    with Session(engine) as session:
        _identity(session)

        for index in range(5):
            _classification(
                session,
                path=f"crop-{index}.jpg",
                confidence=0.50 + index / 100,
            )

        service = RecommendationClusterService(session, max_pool=3)

        proposal = service.clusters(identity="Fibs", species=Species.DOG)

        assert proposal.truncated is True
        assert proposal.candidate_count == 3
        # Capping keeps the strongest candidates, not an arbitrary three.
        assert proposal.clustered_count == 3
        assert {member.path.name for member in proposal.clusters[0].members} == {
            "crop-4.jpg",
            "crop-3.jpg",
            "crop-2.jpg",
        }


def test_a_pet_with_no_pending_candidates_returns_an_empty_proposal(engine):
    with Session(engine) as session:
        _identity(session)

        proposal = RecommendationClusterService(session).clusters(
            identity="Fibs",
            species=Species.DOG,
        )

        assert proposal.clusters == []
        assert proposal.excluded == []
        assert proposal.candidate_count == 0
        assert proposal.truncated is False


def test_clustering_an_unknown_pet_is_an_error(engine):
    with Session(engine) as session:
        _identity(session)

        with pytest.raises(ValueError):
            RecommendationClusterService(session).clusters(
                identity="Nobody",
                species=Species.DOG,
            )

        # Names are unique per species, so the dog Fibs is not the cat Fibs.
        with pytest.raises(ValueError):
            RecommendationClusterService(session).clusters(
                identity="Fibs",
                species=Species.CAT,
            )


def test_approving_a_cluster_creates_one_correction_per_member(engine):
    with Session(engine) as session:
        _identity(session)

        members = [
            _classification(session, path=f"crop-{index}.jpg") for index in range(4)
        ]

        summary = _approval_service(session).approve(
            identity="Fibs",
            species=Species.DOG,
            classification_ids=[member.id for member in members],
        )

        assert summary.applied == 4
        assert summary.skipped == 0

        actions = session.scalars(select(ReviewAction)).all()

        assert len(actions) == 4
        assert {action.action for action in actions} == {ReviewActions.CORRECT}
        assert {action.identity for action in actions} == {"Fibs"}

        examples = session.scalars(select(EmbeddingExample)).all()

        assert len(examples) == 4
        assert {example.source for example in examples} == {EmbeddingSources.REVIEW}
        assert {example.crop_path for example in examples} == {
            f"crop-{index}.jpg" for index in range(4)
        }

        for member in members:
            session.refresh(member)

            assert member.identity == "Fibs"
            assert member.confidence == 1.0
            assert member.source == ClassificationSources.REVIEW


def test_approval_reports_what_it_skipped_and_why(engine):
    with Session(engine) as session:
        _identity(session)

        applied = _classification(session, path="applied.jpg")
        reviewed = _classification(session, path="reviewed.jpg", reviewed=True)
        cat = _classification(session, path="cat.jpg", species=Species.CAT)

        summary = _approval_service(session).approve(
            identity="Fibs",
            species=Species.DOG,
            classification_ids=[
                applied.id,
                applied.id,
                reviewed.id,
                cat.id,
                9999,
            ],
        )

        assert summary.applied == 1
        assert summary.skipped == 4
        assert {(skip.classification_id, skip.reason) for skip in summary.skips} == {
            (applied.id, "duplicate"),
            (reviewed.id, "already-reviewed"),
            (cat.id, "species-mismatch"),
            (9999, "not-found"),
        }


def test_approval_leaves_committed_progress_when_it_fails_midway(engine):
    with Session(engine) as session:
        _identity(session)

        members = [
            _classification(
                session,
                path=f"crop-{index}.jpg",
                embedding_model=FakeEmbedder.MODEL_ID,
            )
            for index in range(7)
        ]

        correction = ExplodingCorrectionService(
            session=session,
            learner=Learner(embedder=FakeEmbedder(), session=session),
            fail_after=5,
        )
        service = ClusterApprovalService(session, correction, batch_size=2)

        with pytest.raises(RuntimeError):
            service.approve(
                identity="Fibs",
                species=Species.DOG,
                classification_ids=[member.id for member in members],
            )

    # A fresh session: only what actually reached disk counts.
    with Session(engine) as session:
        committed = session.scalar(select(func.count()).select_from(ReviewAction))

        # Four members committed in two batches of two; the sixth failed and
        # took only its own uncommitted batch, the fifth, down with it.
        assert committed == 4
        assert session.scalar(select(func.count()).select_from(EmbeddingExample)) == 4


def test_approval_rejects_an_unbounded_request(engine):
    with Session(engine) as session:
        _identity(session)

        service = _approval_service(session)

        with pytest.raises(ValueError):
            service.approve(
                identity="Fibs",
                species=Species.DOG,
                classification_ids=list(range(2000)),
            )


def test_approving_for_an_unknown_pet_is_an_error(engine):
    with Session(engine) as session:
        _identity(session)

        classification = _classification(session, path="a.jpg")

        with pytest.raises(ValueError):
            _approval_service(session).approve(
                identity="Nobody",
                species=Species.DOG,
                classification_ids=[classification.id],
            )

        assert session.scalar(select(func.count()).select_from(ReviewAction)) == 0


def test_approved_members_leave_the_candidate_pool(engine):
    with Session(engine) as session:
        _identity(session)

        members = [
            _classification(session, path=f"crop-{index}.jpg") for index in range(3)
        ]

        service = RecommendationClusterService(session)

        assert (
            service.clusters(identity="Fibs", species=Species.DOG).candidate_count == 3
        )

        _approval_service(session).approve(
            identity="Fibs",
            species=Species.DOG,
            classification_ids=[members[0].id, members[1].id],
        )

        after = service.clusters(identity="Fibs", species=Species.DOG)

        assert after.candidate_count == 1
        assert after.clusters[0].members[0].classification_id == members[2].id


def test_approval_applies_to_exactly_the_submitted_ids(engine):
    """The owner's deselection is honoured: nothing outside the list is touched."""
    with Session(engine) as session:
        _identity(session)

        members = [
            _classification(session, path=f"crop-{index}.jpg") for index in range(4)
        ]

        # The owner deselected the third photo before approving.
        selected = [members[0].id, members[1].id, members[3].id]

        summary = _approval_service(session).approve(
            identity="Fibs",
            species=Species.DOG,
            classification_ids=selected,
        )

        assert summary.applied == 3
        assert summary.skipped == 0

        session.refresh(members[2])

        assert members[2].source != ClassificationSources.REVIEW
        assert members[2].review_actions == []

        reviewed = session.scalars(
            select(ReviewAction.classification_id).order_by(
                ReviewAction.classification_id
            )
        ).all()

        assert list(reviewed) == sorted(selected)


def test_approval_refuses_ids_outside_the_pets_recommendations(engine):
    """
    A submitted id the classifier never proposed this pet for was never in
    the cluster the owner saw, so it is refused rather than labelled.
    """
    with Session(engine) as session:
        _identity(session)
        _identity(session, name="Otto")

        member = _classification(session, path="fibs.jpg")
        other_pet = _classification(session, path="otto.jpg", identity="Otto")
        unclassified = _classification(session, path="unknown.jpg", identity=None)

        summary = _approval_service(session).approve(
            identity="Fibs",
            species=Species.DOG,
            classification_ids=[member.id, other_pet.id, unclassified.id],
        )

        assert summary.applied == 1
        assert {(skip.classification_id, skip.reason) for skip in summary.skips} == {
            (other_pet.id, "not-recommended"),
            (unclassified.id, "not-recommended"),
        }

        for rejected in (other_pet, unclassified):
            session.refresh(rejected)

            assert rejected.identity != "Fibs"
            assert rejected.review_actions == []


def test_approval_accepts_a_crop_where_the_pet_is_only_a_candidate(engine):
    """The pool includes runner-up candidates, so an approval must too."""
    with Session(engine) as session:
        _identity(session)
        _identity(session, name="Otto")

        runner_up = _classification(
            session,
            path="runner-up.jpg",
            identity="Otto",
            candidates=[{"identity": "Fibs", "similarity": 0.61}],
        )

        summary = _approval_service(session).approve(
            identity="Fibs",
            species=Species.DOG,
            classification_ids=[runner_up.id],
        )

        assert summary.applied == 1
        assert summary.skips == []

        session.refresh(runner_up)

        assert runner_up.identity == "Fibs"


def test_approving_an_empty_selection_is_an_error(engine):
    with Session(engine) as session:
        _identity(session)

        _classification(session, path="a.jpg")

        with pytest.raises(ValueError):
            _approval_service(session).approve(
                identity="Fibs",
                species=Species.DOG,
                classification_ids=[],
            )

        assert session.scalar(select(func.count()).select_from(ReviewAction)) == 0


def test_reassign_settles_a_pet_the_classifier_never_proposed(engine):
    """
    The scenario issue #166 exists for: the classifier grouped these crops
    correctly but proposed the wrong pet, and "Otto" was never even a
    runner-up candidate for them. approve() would refuse every one of these
    as "not-recommended" (see
    test_approval_refuses_ids_outside_the_pets_recommendations); reassign()
    is the same write with only that guard lifted.
    """
    with Session(engine) as session:
        _identity(session)
        _identity(session, name="Otto")

        member = _classification(session, path="fibs.jpg")
        unclassified = _classification(session, path="unknown.jpg", identity=None)

        summary = _approval_service(session).reassign(
            identity="Otto",
            species=Species.DOG,
            classification_ids=[member.id, unclassified.id],
        )

        assert summary.applied == 2
        assert summary.skips == []

        for reassigned in (member, unclassified):
            session.refresh(reassigned)

            assert reassigned.identity == "Otto"
            assert reassigned.confidence == 1.0

        actions = session.scalars(select(ReviewAction)).all()

        assert {action.identity for action in actions} == {"Otto"}
        assert {action.original_identity for action in actions} == {"Fibs", None}


def test_reassign_still_enforces_every_other_approval_guard(engine):
    """Only the recommendation-membership check is lifted; nothing else is."""
    with Session(engine) as session:
        _identity(session)
        _identity(session, name="Otto")

        applied = _classification(session, path="applied.jpg")
        reviewed = _classification(session, path="reviewed.jpg", reviewed=True)
        cat = _classification(session, path="cat.jpg", species=Species.CAT)

        summary = _approval_service(session).reassign(
            identity="Otto",
            species=Species.DOG,
            classification_ids=[applied.id, applied.id, reviewed.id, cat.id, 9999],
        )

        assert summary.applied == 1
        assert {(skip.classification_id, skip.reason) for skip in summary.skips} == {
            (applied.id, "duplicate"),
            (reviewed.id, "already-reviewed"),
            (cat.id, "species-mismatch"),
            (9999, "not-found"),
        }


def test_reassigning_to_an_unknown_pet_is_an_error(engine):
    with Session(engine) as session:
        _identity(session)

        classification = _classification(session, path="a.jpg")

        with pytest.raises(ValueError):
            _approval_service(session).reassign(
                identity="Nobody",
                species=Species.DOG,
                classification_ids=[classification.id],
            )

        assert session.scalar(select(func.count()).select_from(ReviewAction)) == 0


class TestConfirmedClusterService:
    """
    Coverage for v1.10's confirmed-photo counterpart of
    `RecommendationClusterService`: same clustering/sorting machinery
    (inherited, not re-tested here), a different pool.
    """

    def test_pool_is_confirmed_photos_only(self, engine):
        with Session(engine) as session:
            _identity(session)

            pending = _classification(session, path="pending.jpg")
            confirmed = _classification(session, path="confirmed.jpg", reviewed=True)

            proposal = ConfirmedClusterService(session).clusters(
                identity="Fibs",
                species=Species.DOG,
            )

            members = {
                member.classification_id
                for cluster in proposal.clusters
                for member in cluster.members
            }

            assert members == {confirmed.id}
            assert pending.id not in members

    def test_pool_excludes_other_identity_and_other_species(self, engine):
        with Session(engine) as session:
            _identity(session)
            _identity(session, name="Fibs", species=Species.CAT)

            _classification(
                session, path="other.jpg", identity="Hermann", reviewed=True
            )
            _classification(
                session,
                path="cat.jpg",
                species=Species.CAT,
                reviewed=True,
            )
            confirmed = _classification(session, path="confirmed.jpg", reviewed=True)

            proposal = ConfirmedClusterService(session).clusters(
                identity="Fibs",
                species=Species.DOG,
            )

            members = {
                member.classification_id
                for cluster in proposal.clusters
                for member in cluster.members
            }

            assert members == {confirmed.id}

    def test_pending_and_confirmed_pools_never_overlap(self, engine):
        """
        A classification is has-a-review-action or not; the two services
        must never both claim it.
        """
        with Session(engine) as session:
            _identity(session)

            _classification(session, path="pending.jpg")
            _classification(session, path="confirmed.jpg", reviewed=True)

            pending = RecommendationClusterService(session).clusters(
                identity="Fibs", species=Species.DOG
            )
            confirmed = ConfirmedClusterService(session).clusters(
                identity="Fibs", species=Species.DOG
            )

            pending_ids = {
                m.classification_id for c in pending.clusters for m in c.members
            }
            confirmed_ids = {
                m.classification_id for c in confirmed.clusters for m in c.members
            }

            assert pending_ids.isdisjoint(confirmed_ids)
            assert pending_ids | confirmed_ids == {
                *pending_ids,
                *confirmed_ids,
            }

    def test_clustering_a_pet_with_no_confirmed_photos_is_empty(self, engine):
        with Session(engine) as session:
            _identity(session)

            _classification(session, path="pending.jpg")

            proposal = ConfirmedClusterService(session).clusters(
                identity="Fibs",
                species=Species.DOG,
            )

            assert proposal.clusters == []
            assert proposal.candidate_count == 0

    def test_confirmed_clusters_report_confidence_and_capture_range(self, engine):
        with Session(engine) as session:
            _identity(session)

            earliest = datetime(2024, 5, 1, tzinfo=UTC)
            latest = datetime(2026, 2, 3, tzinfo=UTC)

            _classification(
                session,
                path="a.jpg",
                confidence=0.72,
                captured_at=earliest,
                reviewed=True,
            )
            _classification(
                session,
                path="b.jpg",
                confidence=0.91,
                captured_at=latest,
                reviewed=True,
            )

            proposal = ConfirmedClusterService(session).clusters(
                identity="Fibs",
                species=Species.DOG,
            )

            cluster = proposal.clusters[0]

            assert cluster.size == 2
            assert cluster.min_similarity == pytest.approx(0.72)
            assert cluster.max_similarity == pytest.approx(0.91)


class TestClusterApprovalServiceMove:
    """Coverage for v1.10's `ClusterApprovalService.move()`."""

    def test_moves_confirmed_photos_to_a_different_pet(self, engine):
        with Session(engine) as session:
            _identity(session)
            _identity(session, name="Otto")

            members = [
                _classification(session, path=f"crop-{index}.jpg", reviewed=True)
                for index in range(3)
            ]

            summary = _approval_service(session).move(
                source_identity="Fibs",
                target_identity="Otto",
                species=Species.DOG,
                classification_ids=[member.id for member in members],
            )

            assert summary.applied == 3
            assert summary.skips == []
            assert summary.identity == "Otto"

            for member in members:
                session.refresh(member)

                assert member.identity == "Otto"
                assert member.confidence == 1.0

            actions = session.scalars(select(ReviewAction)).all()

            # One CORRECT action per member from `reviewed=True`, plus one
            # more per member from the move itself.
            assert len(actions) == 6

    def test_move_refuses_a_pending_i_e_unconfirmed_photo(self, engine):
        with Session(engine) as session:
            _identity(session)
            _identity(session, name="Otto")

            pending = _classification(session, path="pending.jpg")

            summary = _approval_service(session).move(
                source_identity="Fibs",
                target_identity="Otto",
                species=Species.DOG,
                classification_ids=[pending.id],
            )

            assert summary.applied == 0
            assert {
                (skip.classification_id, skip.reason) for skip in summary.skips
            } == {
                (pending.id, "not-confirmed"),
            }

            session.refresh(pending)
            assert pending.identity == "Fibs"

    def test_move_refuses_a_photo_confirmed_for_a_different_pet(self, engine):
        with Session(engine) as session:
            _identity(session)
            _identity(session, name="Otto")
            _identity(session, name="Willow")

            others_photo = _classification(
                session, path="ottos.jpg", identity="Otto", reviewed=True
            )

            summary = _approval_service(session).move(
                source_identity="Fibs",
                target_identity="Willow",
                species=Species.DOG,
                classification_ids=[others_photo.id],
            )

            assert summary.applied == 0
            assert {
                (skip.classification_id, skip.reason) for skip in summary.skips
            } == {
                (others_photo.id, "not-source-pet"),
            }

            session.refresh(others_photo)
            assert others_photo.identity == "Otto"

    def test_move_refuses_species_mismatch_duplicate_and_not_found(self, engine):
        with Session(engine) as session:
            _identity(session)
            _identity(session, name="Otto")
            _identity(session, name="Fibs", species=Species.CAT)

            confirmed = _classification(session, path="confirmed.jpg", reviewed=True)
            cat = _classification(
                session,
                path="cat.jpg",
                species=Species.CAT,
                identity="Fibs",
                reviewed=True,
            )

            summary = _approval_service(session).move(
                source_identity="Fibs",
                target_identity="Otto",
                species=Species.DOG,
                classification_ids=[confirmed.id, confirmed.id, cat.id, 9999],
            )

            assert summary.applied == 1
            assert {
                (skip.classification_id, skip.reason) for skip in summary.skips
            } == {
                (confirmed.id, "duplicate"),
                (cat.id, "species-mismatch"),
                (9999, "not-found"),
            }

    def test_moving_from_or_to_an_unknown_pet_is_an_error(self, engine):
        with Session(engine) as session:
            _identity(session)

            confirmed = _classification(session, path="confirmed.jpg", reviewed=True)

            with pytest.raises(ValueError):
                _approval_service(session).move(
                    source_identity="Nobody",
                    target_identity="Fibs",
                    species=Species.DOG,
                    classification_ids=[confirmed.id],
                )

            with pytest.raises(ValueError):
                _approval_service(session).move(
                    source_identity="Fibs",
                    target_identity="Nobody",
                    species=Species.DOG,
                    classification_ids=[confirmed.id],
                )

            session.refresh(confirmed)
            assert confirmed.identity == "Fibs"

    def test_moving_an_empty_selection_is_an_error(self, engine):
        with Session(engine) as session:
            _identity(session)
            _identity(session, name="Otto")

            with pytest.raises(ValueError):
                _approval_service(session).move(
                    source_identity="Fibs",
                    target_identity="Otto",
                    species=Species.DOG,
                    classification_ids=[],
                )

    def test_move_leaves_the_confirmed_pool(self, engine):
        with Session(engine) as session:
            _identity(session)
            _identity(session, name="Otto")

            moved = _classification(session, path="a.jpg", reviewed=True)

            _approval_service(session).move(
                source_identity="Fibs",
                target_identity="Otto",
                species=Species.DOG,
                classification_ids=[moved.id],
            )

            after = ConfirmedClusterService(session).clusters(
                identity="Fibs", species=Species.DOG
            )

            assert after.clusters == []


def test_clusters_keep_embedding_models_apart(engine):
    """
    After an embedding-model switch the pool mixes vectors of different
    models and dimensions (issue #368). Each model clusters on its own:
    nothing crashes, nothing is hidden, and no cluster mixes models.
    """
    with Session(engine) as session:
        _identity(session)

        _classification(
            session,
            path="new-a.jpg",
            embedding=[1.0, 0.0, 0.0, 0.0],
            embedding_model="new",
        )
        _classification(
            session,
            path="new-b.jpg",
            embedding=[0.99, 0.05, 0.0, 0.0],
            embedding_model="new",
        )
        _classification(
            session, path="old-a.jpg", embedding=[1.0, 0.0], embedding_model="old"
        )
        _classification(
            session, path="old-b.jpg", embedding=[0.99, 0.05], embedding_model="old"
        )

        proposal = RecommendationClusterService(session).clusters(
            identity="Fibs",
            species=Species.DOG,
        )

        assert proposal.excluded == []
        assert proposal.clustered_count == 4

        paths = sorted(
            sorted(member.path.name for member in cluster.members)
            for cluster in proposal.clusters
        )
        assert paths == [["new-a.jpg", "new-b.jpg"], ["old-a.jpg", "old-b.jpg"]]


def test_clusters_never_mix_models_with_the_same_dimension(engine):
    """Same shape is not enough: vectors from two models are not comparable."""
    with Session(engine) as session:
        _identity(session)

        _classification(
            session, path="a.jpg", embedding=[1.0, 0.0, 0.0], embedding_model="a"
        )
        _classification(
            session, path="b.jpg", embedding=[1.0, 0.0, 0.0], embedding_model="b"
        )

        proposal = RecommendationClusterService(session).clusters(
            identity="Fibs",
            species=Species.DOG,
        )

        assert [cluster.size for cluster in proposal.clusters] == [1, 1]


class TestTag:
    """Batch tagging from the Library grid (issue #437)."""

    def test_tags_reviewed_and_unreviewed_photos_as_corrections(self, engine):
        with Session(engine) as session:
            _identity(session, "Fibs")
            _identity(session, "Hermann")
            pending = _classification(session, path="pending.jpg")
            reviewed = _classification(session, path="reviewed.jpg", reviewed=True)
            unknown = _classification(session, path="unknown.jpg", identity=None)
            ids = [pending.id, reviewed.id, unknown.id]

            summary = _approval_service(session).tag(
                identity="Hermann", species=Species.DOG, classification_ids=ids
            )

            assert (summary.applied, summary.skipped) == (3, 0)
            for classification_id in ids:
                classification = session.get(CropClassification, classification_id)
                assert classification.identity == "Hermann"
                assert classification.source == ClassificationSources.REVIEW
                assert classification.review_actions[-1].identity == "Hermann"
            learned = [
                e.identity.name for e in session.scalars(select(EmbeddingExample))
            ]
            assert learned == ["Hermann"] * 3

    def test_unknown_removes_the_pet_and_its_learned_example(self, engine):
        with Session(engine) as session:
            _identity(session, "Fibs")
            photo = _classification(session, path="a.jpg")
            service = _approval_service(session)
            service.tag(
                identity="Fibs", species=Species.DOG, classification_ids=[photo.id]
            )

            summary = service.tag(
                identity=None, species=None, classification_ids=[photo.id]
            )

            assert summary.applied == 1
            assert photo.identity is None
            assert session.scalar(select(func.count(EmbeddingExample.id))) == 0

    def test_reports_each_photo_it_cannot_tag(self, engine):
        with Session(engine) as session:
            _identity(session, "Fibs")
            cat = _classification(session, path="cat.jpg", species=Species.CAT)
            junk = _classification(session, path="junk.jpg")
            junk.crop.not_animal = True
            done = _classification(session, path="done.jpg")
            service = _approval_service(session)
            service.tag(
                identity="Fibs", species=Species.DOG, classification_ids=[done.id]
            )

            summary = service.tag(
                identity="Fibs",
                species=Species.DOG,
                classification_ids=[cat.id, junk.id, done.id, done.id, 999],
            )

            assert summary.applied == 0
            assert [skip.reason for skip in summary.skips] == [
                "species-mismatch",
                "not-an-animal",
                "unchanged",
                "duplicate",
                "not-found",
            ]
            assert len(done.review_actions) == 1

    @pytest.mark.parametrize(
        ("identity", "species", "ids"),
        [
            ("Nobody", Species.DOG, [1]),
            ("Fibs", None, [1]),
            ("Fibs", Species.DOG, []),
        ],
    )
    def test_refuses_an_invalid_request(self, engine, identity, species, ids):
        with Session(engine) as session:
            _identity(session, "Fibs")

            with pytest.raises(ValueError):
                _approval_service(session).tag(
                    identity=identity, species=species, classification_ids=ids
                )


class LockProbeEmbedder(FakeEmbedder):
    """Records whether another connection could write while the model runs."""

    def __init__(self, database_path):
        super().__init__()
        self.database_path = database_path
        self.lock_was_free = []

    def embed(self, path):
        with closing(sqlite3.connect(self.database_path, timeout=0)) as probe:
            try:
                probe.execute("BEGIN IMMEDIATE")
                self.lock_was_free.append(True)
            except sqlite3.OperationalError:
                self.lock_was_free.append(False)

        return super().embed(path)


class TestBatchInference:
    """Bulk corrections must not hold the write lock while the model runs (issue #458)."""

    def test_reuses_stored_embeddings(self, engine):
        with Session(engine) as session:
            _identity(session, "Hermann")
            vector = [0.0, 1.0, 0.0]
            photos = [
                _classification(
                    session,
                    path=f"{index}.jpg",
                    embedding=vector,
                    embedding_model=FakeEmbedder.MODEL_ID,
                )
                for index in range(3)
            ]
            embedder = FakeEmbedder()

            summary = _approval_service(session, embedder).tag(
                identity="Hermann",
                species=Species.DOG,
                classification_ids=[photo.id for photo in photos],
            )

            assert summary.applied == 3
            assert embedder.calls == 0
            examples = session.scalars(select(EmbeddingExample)).all()
            assert len(examples) == 3
            for example in examples:
                assert blob_to_embedding(example.embedding).tolist() == vector
                assert example.embedding_model == FakeEmbedder.MODEL_ID

    def test_releases_the_write_lock_before_running_the_model(self, engine):
        with Session(engine) as session:
            _identity(session, "Hermann")
            # The stored embeddings come from another model, so each one is recomputed,
            # except for the photo in the middle.
            models = ["old:model", "old:model", FakeEmbedder.MODEL_ID, "old:model"]
            photos = [
                _classification(session, path=f"{index}.jpg", embedding_model=model)
                for index, model in enumerate(models)
            ]
            embedder = LockProbeEmbedder(engine.url.database)

            summary = _approval_service(session, embedder).tag(
                identity="Hermann",
                species=Species.DOG,
                classification_ids=[photo.id for photo in photos],
            )

            assert summary.applied == 4
            assert embedder.lock_was_free == [True, True, True]

    def test_keeps_every_finished_photo_when_the_model_fails(self, engine):
        with Session(engine) as session:
            _identity(session)
            ids = [_classification(session, path=f"{i}.jpg").id for i in range(7)]

            with pytest.raises(RuntimeError):
                _approval_service(session, ExplodingEmbedder(fail_after=5)).tag(
                    identity="Fibs", species=Species.DOG, classification_ids=ids
                )

        with Session(engine) as session:
            assert session.scalar(select(func.count(ReviewAction.id))) == 5
            assert session.scalar(select(func.count(EmbeddingExample.id))) == 5
