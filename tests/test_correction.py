from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy.orm import Session

from immich_dog_tagger.classifier import IdentityClassifier
from immich_dog_tagger.embeddings import blob_to_embedding, embedding_to_blob
from immich_dog_tagger.enums import (
    ClassificationSources,
    EmbeddingSources,
    ReviewActions,
    Species,
)
from immich_dog_tagger.models import (
    Asset,
    Crop,
    CropClassification,
    Detection,
    EmbeddingExample,
    Identity,
    ReviewAction,
)
from immich_dog_tagger.services.correction import (
    ClassificationCorrectionService,
    ClassificationNotFoundError,
    NothingToUndoError,
)
from immich_dog_tagger.services.learner import Learner
from immich_dog_tagger.services.review_query import ReviewQueryService
from tests.conftest import create_test_classification


class FakeEmbedder:
    MODEL_ID = "fake:test"

    def embed(self, path):
        return np.array([1, 0, 0], dtype=np.float32)


class FakeLearner:
    def __init__(self):
        self.calls = []
        self.embedder = FakeEmbedder()

    def learn_image(
        self,
        identity,
        image_path,
        species=None,
        source=None,
        captured_at=None,
        latitude=None,
        longitude=None,
        embedding=None,
    ):
        self.calls.append(
            {
                "identity": identity,
                "image_path": image_path,
                "species": species,
                "source": source,
                "captured_at": captured_at,
                "latitude": latitude,
                "longitude": longitude,
            }
        )


def test_correction_marks_classification_as_review(engine):
    with Session(engine) as session:
        crop = Crop(
            detection_id=1,
            path="test.jpg",
        )

        classification = CropClassification(
            crop=crop,
            identity=None,
            confidence=0.4,
        )

        session.add(classification)
        session.commit()

        service = ClassificationCorrectionService(session)

        service.correct(
            classification.id,
            "Hermann",
        )

        session.commit()

        result = session.get(
            CropClassification,
            classification.id,
        )

        assert result.identity == "Hermann"
        assert result.confidence == 1.0
        assert result.source == ClassificationSources.REVIEW


def test_correction_rejects_unknown_classification(engine):
    with Session(engine) as session:
        service = ClassificationCorrectionService(session)

        try:
            service.correct(
                999,
                "Hermann",
            )
        except ValueError as exc:
            assert str(exc) == "Classification 999 not found"
        else:
            raise AssertionError("Expected ValueError")


def test_correction_learns_from_review(engine):
    with Session(engine) as session:
        crop = Crop(
            detection_id=1,
            path="hermann.jpg",
        )

        classification = CropClassification(
            crop=crop,
            identity=None,
            confidence=0.4,
        )

        session.add(classification)
        session.commit()

        learner = FakeLearner()

        service = ClassificationCorrectionService(
            session,
            learner,
        )

        service.correct(
            classification.id,
            "Hermann",
        )

        assert learner.calls == [
            {
                "identity": "Hermann",
                "image_path": Path("hermann.jpg"),
                "species": Species.DOG,
                "source": EmbeddingSources.REVIEW,
                "captured_at": None,
                "latitude": None,
                "longitude": None,
            }
        ]


def test_correction_creates_embedding_example(
    engine,
):
    from unittest.mock import Mock

    with Session(engine) as session:
        crop = Crop(
            detection_id=1,
            path="fib.jpg",
        )

        session.add(crop)
        session.flush()

        classification = CropClassification(
            crop=crop,
            identity=None,
            confidence=0.2,
            source=ClassificationSources.AUTO,
        )

        session.add(classification)
        session.commit()

        learner = Mock()

        service = ClassificationCorrectionService(
            session,
            learner,
        )

        service.correct(
            classification.id,
            "Fibs",
        )

        learner.learn_image.assert_called_once()

        result = session.query(CropClassification).one()

        assert result.identity == "Fibs"
        assert result.confidence == 1.0
        assert result.source == ClassificationSources.REVIEW


def test_correction_creates_review_embedding_example(
    engine,
):
    import numpy as np

    class FakeEmbedder:
        MODEL_ID = "fake:test"

        def embed(self, path):
            return np.array(
                [1, 0, 0],
                dtype=np.float32,
            )

    with Session(engine) as session:
        crop = Crop(
            detection_id=1,
            path="fib.jpg",
        )

        session.add(crop)
        session.flush()

        classification = CropClassification(
            crop=crop,
            identity=None,
            confidence=0.2,
            source=ClassificationSources.AUTO,
        )

        session.add(classification)
        session.commit()

        learner = Learner(
            FakeEmbedder(),
            session,
        )

        service = ClassificationCorrectionService(
            session,
            learner,
        )

        service.correct(
            classification.id,
            "Fibs",
        )

        examples = session.query(EmbeddingExample).all()

        assert len(examples) == 1
        assert examples[0].crop_path == "fib.jpg"
        assert examples[0].source == EmbeddingSources.REVIEW


def test_correction_apply_updates_classification(engine):

    with Session(engine) as session:
        crop = Crop(
            detection_id=1,
            path="test.jpg",
        )

        session.add(crop)
        session.flush()

        classification = CropClassification(
            crop=crop,
            identity=None,
            confidence=0.4,
            source=ClassificationSources.AUTO,
        )

        session.add(classification)
        session.commit()

        service = ClassificationCorrectionService(
            session,
            FakeLearner(),
        )

        result = service.correct(
            classification.id,
            "Hermann",
        )

        session.commit()

        assert result.identity == "Hermann"
        assert result.confidence == 1.0
        assert result.source == ClassificationSources.REVIEW


def test_correction_apply_teaches_learner(engine):
    from unittest.mock import Mock

    with Session(engine) as session:
        crop = Crop(
            detection_id=1,
            path="test.jpg",
        )

        session.add(crop)
        session.flush()

        classification = CropClassification(
            crop=crop,
            identity=None,
            confidence=0.4,
            source=ClassificationSources.AUTO,
        )

        session.add(classification)
        session.commit()

        learner = Mock()

        service = ClassificationCorrectionService(
            session,
            learner,
        )

        service.correct(
            classification.id,
            "Hermann",
        )

        learner.learn_image.assert_called_once()


def test_duplicate_correction_does_not_duplicate_embedding_example(
    engine,
):
    import numpy as np

    class FakeEmbedder:
        MODEL_ID = "fake:test"

        def embed(self, path):
            return np.array(
                [1, 0, 0],
                dtype=np.float32,
            )

    with Session(engine) as session:
        crop = Crop(
            detection_id=1,
            path="fib.jpg",
        )

        session.add(crop)
        session.flush()

        classification = CropClassification(
            crop=crop,
            identity=None,
            confidence=0.2,
            source=ClassificationSources.AUTO,
        )

        session.add(classification)
        session.commit()

        learner = Learner(
            FakeEmbedder(),
            session,
        )

        service = ClassificationCorrectionService(
            session,
            learner,
        )

        service.correct(
            classification.id,
            "Fibs",
        )

        service.correct(
            classification.id,
            "Fibs",
        )

        examples = session.query(EmbeddingExample).all()

        assert len(examples) == 1


def test_correction_creates_review_action(session):
    classification = create_test_classification(session)

    classification.identity = "Fibs"
    session.commit()

    service = ClassificationCorrectionService(session)

    service.correct(
        classification.id,
        "Hermann",
    )

    action = session.query(ReviewAction).one()

    assert action.classification_id == classification.id
    assert action.action == ReviewActions.CORRECT
    assert action.original_identity == "Fibs"
    assert action.identity == "Hermann"


def test_skipped_review_item_not_returned(session):
    classification = create_test_classification(session)

    session.add(
        ReviewAction(
            classification_id=classification.id,
            action=ReviewActions.SKIP,
        )
    )

    session.commit()

    service = ReviewQueryService(session)

    items = service.active_review()

    assert classification.id not in [item.classification_id for item in items]


def test_correction_learns_review_example_with_captured_at(engine, tmp_path):
    class FakeLearner:
        def __init__(self):
            self.calls = []
            self.embedder = FakeEmbedder()

        def learn_image(
            self,
            identity,
            image_path,
            *,
            species=None,
            source,
            captured_at=None,
            latitude=None,
            longitude=None,
            embedding=None,
        ):
            self.calls.append(
                {
                    "identity": identity,
                    "image_path": image_path,
                    "species": species,
                    "source": source,
                    "captured_at": captured_at,
                    "latitude": latitude,
                    "longitude": longitude,
                }
            )

    image_path = tmp_path / "fibs.jpg"
    image_path.write_bytes(b"fake image")

    captured_at = datetime(2025, 1, 15, 12, 30, tzinfo=UTC)

    with Session(engine) as session:
        asset = Asset(
            immich_asset_id="asset-1",
            checksum="checksum",
            extension=".jpg",
            captured_at=captured_at,
            latitude=40.7128,
            longitude=-74.0060,
        )

        detection = Detection(
            asset=asset,
            label="dog",
            confidence=0.99,
            x1=0,
            y1=0,
            x2=100,
            y2=100,
        )

        crop = Crop(
            detection=detection,
            path=str(image_path),
        )

        classification = CropClassification(
            crop=crop,
            identity=None,
            confidence=0.5,
            candidates=[],
        )

        session.add(classification)
        session.commit()

        learner = FakeLearner()

        service = ClassificationCorrectionService(
            session,
            learner=learner,
        )

        service.correct(
            classification.id,
            "Fibs",
        )

        assert learner.calls == [
            {
                "identity": "Fibs",
                "image_path": image_path,
                "species": Species.DOG,
                "source": EmbeddingSources.REVIEW,
                "captured_at": captured_at.replace(tzinfo=None),
                "latitude": 40.7128,
                "longitude": -74.0060,
            }
        ]


def test_re_review_under_different_identity_supersedes_stale_example(engine, tmp_path):
    """DT-1003: re-reviewing a crop under a new identity must not leave the
    stale embedding example from the previous correction behind."""
    import numpy as np

    class FakeEmbedder:
        MODEL_ID = "fake:test"

        def embed(self, path):
            return np.array([1, 0, 0], dtype=np.float32)

    image_path = tmp_path / "dog.jpg"
    image_path.write_bytes(b"fake")

    with Session(engine) as session:
        crop = Crop(detection_id=1, path=str(image_path))
        session.add(crop)
        session.flush()

        classification = CropClassification(
            crop=crop,
            identity=None,
            confidence=0.2,
            source=ClassificationSources.AUTO,
        )
        session.add(classification)
        session.commit()

        learner = Learner(FakeEmbedder(), session)
        service = ClassificationCorrectionService(session, learner)

        service.correct(classification.id, "Fibs")
        service.correct(classification.id, "Hermann")

        examples = session.query(EmbeddingExample).all()

        assert len(examples) == 1
        assert examples[0].identity.name == "Hermann"

        result = session.get(CropClassification, classification.id)
        assert result.identity == "Hermann"


def test_correcting_to_unknown_removes_stale_embedding_example(engine, tmp_path):
    """DT-1003: correcting a crop to Unknown removes any reference example
    it previously contributed, instead of leaving stale learned data."""
    import numpy as np

    class FakeEmbedder:
        MODEL_ID = "fake:test"

        def embed(self, path):
            return np.array([1, 0, 0], dtype=np.float32)

    image_path = tmp_path / "dog.jpg"
    image_path.write_bytes(b"fake")

    with Session(engine) as session:
        crop = Crop(detection_id=1, path=str(image_path))
        session.add(crop)
        session.flush()

        classification = CropClassification(
            crop=crop,
            identity=None,
            confidence=0.2,
            source=ClassificationSources.AUTO,
        )
        session.add(classification)
        session.commit()

        learner = Learner(FakeEmbedder(), session)
        service = ClassificationCorrectionService(session, learner)

        service.correct(classification.id, "Fibs")
        assert session.query(EmbeddingExample).count() == 1

        service.correct(classification.id, "Unknown")

        assert session.query(EmbeddingExample).count() == 0

        result = session.get(CropClassification, classification.id)
        assert result.identity == "Unknown"


def test_correct_species_rescores_against_new_species_pool(engine):
    with Session(engine) as session:
        # A dog "Max" and a cat "Max" whose examples would be each other's
        # nearest neighbor if species scoping were broken.
        dog_max = Identity(name="Max", species=Species.DOG)
        cat_max = Identity(name="Max", species=Species.CAT)
        session.add_all([dog_max, cat_max])
        session.flush()

        session.add(
            EmbeddingExample(
                identity_id=dog_max.id,
                crop_path="dog-max.jpg",
                embedding=embedding_to_blob(np.array([0, 1, 0], dtype=np.float32)),
                source=EmbeddingSources.BOOTSTRAP,
            )
        )
        session.add(
            EmbeddingExample(
                identity_id=cat_max.id,
                crop_path="cat-max.jpg",
                embedding=embedding_to_blob(np.array([1, 0, 0], dtype=np.float32)),
                source=EmbeddingSources.BOOTSTRAP,
            )
        )

        crop = Crop(detection_id=1, path="mystery.jpg", species=Species.DOG)
        session.add(crop)
        session.flush()

        classification = CropClassification(
            crop=crop,
            identity=None,
            confidence=-1.0,
            source=ClassificationSources.AUTO,
            embedding=embedding_to_blob(np.array([0.95, 0.05, 0], dtype=np.float32)),
        )
        session.add(classification)
        session.commit()

        service = ClassificationCorrectionService(
            session,
            classifier=IdentityClassifier(session),
        )

        result = service.correct_species(classification.id, Species.CAT)

        assert crop.species == Species.CAT
        assert result.identity == "Max"
        assert result.confidence > 0.9
        assert result.source == ClassificationSources.AUTO

        # No ReviewAction should be written -- a species correction doesn't
        # decide an identity, so it must not mark the item as reviewed and
        # drop it from the active review queue.
        assert session.query(ReviewAction).count() == 0


def test_correct_species_with_legacy_embedding_ignores_other_model_examples(engine):
    """
    Issue #362: POST /classifications/{id}/species returned 404 because rescoring a crop whose
    embedding predates the model swap (ADR-010) against a newer, longer example raised a shape
    ValueError. The crop must be rescored only against examples from its own model.
    """
    with Session(engine) as session:
        legacy_cat = Identity(name="Legacy", species=Species.CAT)
        current_cat = Identity(name="Current", species=Species.CAT)
        session.add_all([legacy_cat, current_cat])
        session.flush()

        session.add_all(
            [
                EmbeddingExample(
                    identity_id=legacy_cat.id,
                    crop_path="legacy-cat.jpg",
                    embedding=embedding_to_blob(np.array([1, 0], dtype=np.float32)),
                    embedding_model="old:model",
                    source=EmbeddingSources.BOOTSTRAP,
                ),
                EmbeddingExample(
                    identity_id=current_cat.id,
                    crop_path="current-cat.jpg",
                    embedding=embedding_to_blob(np.array([1, 0, 0], dtype=np.float32)),
                    embedding_model="new:model",
                    source=EmbeddingSources.BOOTSTRAP,
                ),
            ]
        )

        crop = Crop(detection_id=1, path="mystery.jpg", species=Species.DOG)
        session.add(crop)
        session.flush()

        classification = CropClassification(
            crop=crop,
            identity=None,
            confidence=-1.0,
            source=ClassificationSources.AUTO,
            embedding=embedding_to_blob(np.array([1, 0], dtype=np.float32)),
            embedding_model="old:model",
        )
        session.add(classification)
        session.commit()

        service = ClassificationCorrectionService(
            session,
            classifier=IdentityClassifier(session),
        )

        result = service.correct_species(classification.id, Species.CAT)

        assert crop.species == Species.CAT
        assert result.identity == "Legacy"


def test_correct_species_noop_when_unchanged(engine):
    with Session(engine) as session:
        crop = Crop(detection_id=1, path="dog.jpg", species=Species.DOG)
        session.add(crop)
        session.flush()

        classification = CropClassification(
            crop=crop,
            identity="Hermann",
            confidence=0.95,
            source=ClassificationSources.REVIEW,
            embedding=embedding_to_blob(np.array([1, 0, 0], dtype=np.float32)),
        )
        session.add(classification)
        session.commit()

        service = ClassificationCorrectionService(session)

        result = service.correct_species(classification.id, Species.DOG)

        assert result.identity == "Hermann"
        assert result.confidence == 0.95
        assert result.source == ClassificationSources.REVIEW


def test_correct_species_forgets_stale_learning_example(engine, tmp_path):
    image_path = tmp_path / "dog.jpg"
    image_path.write_bytes(b"fake")

    with Session(engine) as session:
        dog_hermann = Identity(name="Hermann", species=Species.DOG)
        session.add(dog_hermann)
        session.flush()

        session.add(
            EmbeddingExample(
                identity_id=dog_hermann.id,
                crop_path=str(image_path),
                embedding=embedding_to_blob(np.array([1, 0, 0], dtype=np.float32)),
                source=EmbeddingSources.REVIEW,
            )
        )

        crop = Crop(detection_id=1, path=str(image_path), species=Species.DOG)
        session.add(crop)
        session.flush()

        classification = CropClassification(
            crop=crop,
            identity="Hermann",
            confidence=1.0,
            source=ClassificationSources.REVIEW,
            embedding=embedding_to_blob(np.array([1, 0, 0], dtype=np.float32)),
        )
        session.add(classification)
        session.commit()

        learner = Learner(embedder=None, session=session)
        service = ClassificationCorrectionService(session, learner=learner)

        service.correct_species(classification.id, Species.CAT)

        assert session.query(EmbeddingExample).count() == 0


def test_correct_species_cat_to_dog_forgets_stale_example_and_rescores(
    engine, tmp_path
):
    """
    Regression test for issue #356. Every existing correct_species() test
    above only exercised Dog->Cat; investigating a report that Cat->Dog
    "didn't work" in Review found this direction was never actually broken
    at this layer (the real cause was a stale classification_id after
    another repair/reprocess elsewhere, fixed in the API/frontend), but the
    missing coverage meant a real regression here could have gone
    unnoticed. Mirrors test_correct_species_forgets_stale_learning_example
    and test_correct_species_rescores_against_new_species_pool, direction
    reversed.
    """
    image_path = tmp_path / "cat.jpg"
    image_path.write_bytes(b"fake")

    with Session(engine) as session:
        cat_whiskers = Identity(name="Whiskers", species=Species.CAT)
        dog_max = Identity(name="Max", species=Species.DOG)
        session.add_all([cat_whiskers, dog_max])
        session.flush()

        session.add(
            EmbeddingExample(
                identity_id=cat_whiskers.id,
                crop_path=str(image_path),
                embedding=embedding_to_blob(np.array([1, 0, 0], dtype=np.float32)),
                source=EmbeddingSources.REVIEW,
            )
        )
        session.add(
            EmbeddingExample(
                identity_id=dog_max.id,
                crop_path="dog-max.jpg",
                embedding=embedding_to_blob(np.array([0, 1, 0], dtype=np.float32)),
                source=EmbeddingSources.BOOTSTRAP,
            )
        )

        crop = Crop(detection_id=1, path=str(image_path), species=Species.CAT)
        session.add(crop)
        session.flush()

        classification = CropClassification(
            crop=crop,
            identity="Whiskers",
            confidence=1.0,
            source=ClassificationSources.REVIEW,
            embedding=embedding_to_blob(np.array([0.05, 0.95, 0], dtype=np.float32)),
        )
        session.add(classification)
        session.commit()

        learner = Learner(embedder=None, session=session)
        service = ClassificationCorrectionService(
            session,
            learner=learner,
            classifier=IdentityClassifier(session),
        )

        result = service.correct_species(classification.id, Species.DOG)

        assert crop.species == Species.DOG
        assert result.identity == "Max"
        assert result.confidence > 0.9
        assert result.source == ClassificationSources.AUTO

        # The stale Cat example is forgotten, same as the Dog->Cat direction.
        assert (
            session.query(EmbeddingExample).filter_by(crop_path=str(image_path)).count()
            == 0
        )

        # No ReviewAction should be written -- a species correction doesn't
        # decide an identity.
        assert session.query(ReviewAction).count() == 0


def test_correction_does_not_hold_write_lock_during_embedding_inference(
    engine, tmp_path
):
    """
    Regression test for issue #234: correct() used to autoflush the
    ReviewAction/classification writes -- taking state.db's write lock --
    and only afterwards call the learner's embedder to compute a reference
    example. That meant a single review correction held the write lock for
    however long OpenCLIP inference took, blocking every other writer in
    the app (e.g. POST /jobs creating a new Sync job) until it either
    finished or exhausted the busy_timeout. The embedder must run before
    any write touches the session, so the lock is only held for the fast
    writes at the end.
    """
    import sqlite3
    import threading

    class SlowEmbedder:
        MODEL_ID = "fake:test"

        def __init__(self):
            self.embed_started = threading.Event()
            self.release = threading.Event()

        def embed(self, path):
            self.embed_started.set()
            assert self.release.wait(timeout=5), "test did not release embed() in time"
            return np.array([1, 0, 0], dtype=np.float32)

    image_path = tmp_path / "fibs.jpg"
    image_path.write_bytes(b"fake")

    with Session(engine) as session:
        crop = Crop(detection_id=1, path=str(image_path))
        session.add(crop)
        session.flush()

        classification = CropClassification(
            crop=crop,
            identity=None,
            confidence=0.2,
            source=ClassificationSources.AUTO,
        )
        session.add(classification)
        session.commit()

        embedder = SlowEmbedder()
        learner = Learner(embedder, session)
        service = ClassificationCorrectionService(session, learner)

        results = {}

        def run_correction():
            results["classification"] = service.correct(classification.id, "Fibs")

        thread = threading.Thread(target=run_correction)
        thread.start()

        assert embedder.embed_started.wait(timeout=5), "embed() was never called"

        # correct() is now blocked inside embed(). If it had already taken
        # state.db's write lock (the pre-fix ordering), this independent
        # connection's own write transaction would hang until the
        # busy_timeout -- instead it must succeed immediately.
        probe = sqlite3.connect(str(tmp_path / "state.db"), timeout=0)
        try:
            probe.execute("BEGIN IMMEDIATE")
            probe.execute(
                "INSERT INTO identities (species, name, is_active) "
                "VALUES ('DOG', 'Probe', 1)"
            )
            probe.commit()
        finally:
            probe.close()

        embedder.release.set()
        thread.join(timeout=5)

    assert results["classification"].identity == "Fibs"


@pytest.mark.parametrize(
    ("embedding", "embedding_model", "learned"),
    [
        ([0, 1, 0], "fake:test", [0, 1, 0]),
        ([0, 1, 0], "old:model", [1, 0, 0]),
        (None, None, [1, 0, 0]),
    ],
    ids=["current-model", "other-model", "missing"],
)
def test_correction_learns_the_stored_embedding_only_from_the_current_model(
    engine, embedding, embedding_model, learned
):
    """Issue #458: a usable stored embedding makes running the model again unnecessary."""
    with Session(engine) as session:
        classification = CropClassification(
            crop=Crop(detection_id=1, path="fibs.jpg"),
            identity=None,
            confidence=0.2,
            embedding=(
                embedding_to_blob(np.array(embedding, dtype=np.float32))
                if embedding
                else None
            ),
            embedding_model=embedding_model,
        )
        session.add(classification)
        session.commit()

        ClassificationCorrectionService(
            session, Learner(FakeEmbedder(), session)
        ).correct(classification.id, "Fibs")

        example = session.query(EmbeddingExample).one()
        assert blob_to_embedding(example.embedding).tolist() == learned
        assert example.embedding_model == "fake:test"


def test_correct_species_rejects_unknown_classification(engine):
    with Session(engine) as session:
        service = ClassificationCorrectionService(session)

        try:
            service.correct_species(999, Species.CAT)
        except ValueError as exc:
            assert str(exc) == "Classification 999 not found"
        else:
            raise AssertionError("Expected ValueError")


def _pending_dog_classification(session: Session) -> CropClassification:
    max_dog = Identity(name="Max", species=Species.DOG)
    session.add(max_dog)
    session.flush()

    session.add(
        EmbeddingExample(
            identity_id=max_dog.id,
            crop_path="max.jpg",
            embedding=embedding_to_blob(np.array([1, 0, 0], dtype=np.float32)),
            source=EmbeddingSources.BOOTSTRAP,
        )
    )

    crop = Crop(detection_id=1, path="pending.jpg", species=Species.DOG)
    session.add(crop)
    session.flush()

    classification = CropClassification(
        crop=crop,
        identity="Max",
        confidence=0.7,
        source=ClassificationSources.AUTO,
        embedding=embedding_to_blob(np.array([0.9, 0.1, 0], dtype=np.float32)),
    )
    session.add(classification)
    session.commit()

    return classification


def test_undo_correction_restores_prediction_and_forgets_example(engine):
    """
    Issue #382: undo removes the CORRECT action and its learning example,
    then rescores. The crop's own example must be gone before rescoring, or
    it would match itself as "Bella" with similarity 1.0.
    """
    with Session(engine) as session:
        classification = _pending_dog_classification(session)
        service = ClassificationCorrectionService(
            session,
            Learner(embedder=FakeEmbedder(), session=session),
            IdentityClassifier(session),
        )

        service.correct(classification.id, "Bella")

        result = ClassificationCorrectionService(
            session,
            Learner(embedder=FakeEmbedder(), session=session),
            IdentityClassifier(session),
        ).undo_correction(classification.id)

        assert result.identity == "Max"
        assert result.confidence < 1.0
        assert result.source == ClassificationSources.AUTO
        assert session.query(ReviewAction).count() == 0
        assert (
            session.query(EmbeddingExample)
            .filter(EmbeddingExample.crop_path == "pending.jpg")
            .count()
            == 0
        )
        assert ReviewQueryService(session).item_for_classification(classification.id)


def test_undo_correction_removes_only_latest_action(engine):
    with Session(engine) as session:
        classification = _pending_dog_classification(session)
        service = ClassificationCorrectionService(session)

        service.correct(classification.id, "Bella")
        service.correct(classification.id, "Max")
        service.undo_correction(classification.id)

        actions = session.query(ReviewAction).all()
        assert [action.identity for action in actions] == ["Bella"]


def test_undo_correction_rejects_skip(engine):
    with Session(engine) as session:
        classification = _pending_dog_classification(session)
        session.add(
            ReviewAction(
                classification_id=classification.id,
                action=ReviewActions.SKIP,
            )
        )
        session.commit()

        service = ClassificationCorrectionService(session)

        try:
            service.undo_correction(classification.id)
        except NothingToUndoError:
            pass
        else:
            raise AssertionError("Expected NothingToUndoError")

        assert session.query(ReviewAction).count() == 1


def test_undo_correction_rejects_unknown_classification(engine):
    with Session(engine) as session:
        service = ClassificationCorrectionService(session)

        try:
            service.undo_correction(999)
        except ClassificationNotFoundError:
            pass
        else:
            raise AssertionError("Expected ClassificationNotFoundError")
