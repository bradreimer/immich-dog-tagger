import logging
from dataclasses import dataclass

from immich_dog_tagger.enums import ClassificationMode
from immich_dog_tagger.services.pipeline import BATCH_SIZE, PipelineService


@dataclass
class FakeDetectionSummary:
    dogs: int
    cats: int = 0


@dataclass
class FakeClassificationSummary:
    classified: int


class FakeScanner:
    def __init__(self, scanned=10):
        self.called = False
        self.limit = None
        self.force = None
        self._scanned = scanned

    def scan(
        self,
        limit=None,
        force=False,
        should_cancel=None,
        incremental=False,
    ):
        self.called = True
        self.limit = limit
        self.force = force
        self.incremental = incremental
        return self._scanned


class FakeDownloader:
    """Returns `count` on its first call and 0 after, like the real
    status-filtered query once everything it found has been downloaded."""

    def __init__(self, count=8):
        self.called = False
        self.calls = 0
        self._count = count

    def download_pending(
        self,
        limit=None,
        force=False,
        should_cancel=None,
    ):
        self.called = True
        self.calls += 1
        return self._count if self.calls == 1 else 0


class FakeDetector:
    def __init__(self, dogs=5):
        self.called = False
        self.calls = 0
        self._dogs = dogs

    def run(
        self,
        limit=None,
        force=False,
        should_cancel=None,
    ):
        self.called = True
        self.calls += 1
        return FakeDetectionSummary(
            dogs=self._dogs if self.calls == 1 else 0,
        )


class FakeClassifier:
    def __init__(self, classified=5):
        self.called = False
        self.calls = 0
        self._classified = classified

    def classify(
        self,
        limit=None,
        mode=None,
        should_cancel=None,
    ):
        self.called = True
        self.calls += 1
        return FakeClassificationSummary(
            classified=self._classified if self.calls == 1 else 0,
        )


class PoolDownloader:
    """Simulates a status-filtered query draining a fixed-size backlog:
    each call returns min(limit, remaining) and advances."""

    def __init__(self, total):
        self.remaining = total
        self.limits = []

    def download_pending(self, limit=None, force=False, should_cancel=None):
        self.limits.append(limit)
        n = min(limit, self.remaining) if limit is not None else self.remaining
        self.remaining -= n
        return n


class PoolDetector:
    def __init__(self, total):
        self.remaining = total
        self.limits = []

    def run(self, limit=None, force=False, should_cancel=None):
        self.limits.append(limit)
        n = min(limit, self.remaining) if limit is not None else self.remaining
        self.remaining -= n
        return FakeDetectionSummary(dogs=n)


class PoolClassifier:
    def __init__(self, total):
        self.remaining = total
        self.limits = []

    def classify(self, limit=None, mode=None, should_cancel=None):
        self.limits.append(limit)
        n = min(limit, self.remaining) if limit is not None else self.remaining
        self.remaining -= n
        return FakeClassificationSummary(classified=n)


def test_pipeline_runs_all_steps():
    scanner = FakeScanner()
    downloader = FakeDownloader()
    detector = FakeDetector()
    classifier = FakeClassifier()

    service = PipelineService(
        scanner,
        downloader,
        detector,
        classifier,
    )

    summary = service.run()

    assert summary.scanned == 10
    assert summary.downloaded == 8
    assert summary.detected == 5
    assert summary.classified == 5

    assert scanner.called
    assert downloader.called
    assert detector.called
    assert classifier.called


def test_pipeline_runs_steps_in_order():
    calls = []

    class OrderedScanner:
        def scan(self, limit=None, force=False, should_cancel=None, incremental=False):
            calls.append("scan")
            return 1

    class OrderedDownloader:
        def __init__(self):
            self.n = 0

        def download_pending(self, limit=None, force=False, should_cancel=None):
            calls.append("download")
            self.n += 1
            return 1 if self.n == 1 else 0

    class OrderedDetector:
        def __init__(self):
            self.n = 0

        def run(self, limit=None, force=False, should_cancel=None):
            calls.append("detect")
            self.n += 1

            return FakeDetectionSummary(
                dogs=1 if self.n == 1 else 0,
            )

    class OrderedClassifier:
        def __init__(self):
            self.n = 0

        def classify(self, limit=None, mode=None, should_cancel=None):
            calls.append("classify")
            self.n += 1

            return FakeClassificationSummary(
                classified=1 if self.n == 1 else 0,
            )

    service = PipelineService(
        OrderedScanner(),
        OrderedDownloader(),
        OrderedDetector(),
        OrderedClassifier(),
    )

    service.run()

    # One batch finds work, a second (empty) batch confirms the backlog is
    # drained before the loop stops.
    assert calls == [
        "scan",
        "download",
        "detect",
        "classify",
        "download",
        "detect",
        "classify",
    ]


def test_pipeline_reports_progress():
    messages = []

    service = PipelineService(
        FakeScanner(),
        FakeDownloader(),
        FakeDetector(),
        FakeClassifier(),
    )

    service.run(
        progress=messages.append,
    )

    assert messages == [
        "Scanning Immich",
        "Scanned 10 assets",
        "Downloading assets",
        "Downloaded 8 assets",
        "Detecting dogs and cats",
        "Detected 5 dog(s) and 0 cat(s)",
        "Classifying crops",
        "Classified 5 crops",
        "Full pipeline batch 1 complete: 8/10 asset(s) processed this run",
        "Downloading assets",
        "Downloaded 0 assets",
        "Detecting dogs and cats",
        "Detected 0 dog(s) and 0 cat(s)",
        "Classifying crops",
        "Classified 0 crops",
    ]


def test_pipeline_passes_limit_to_steps():
    received = {}

    class LimitedDownloader:
        def download_pending(self, limit=None, force=False, should_cancel=None):
            received["download"] = limit
            return 0

    class LimitedDetector:
        def run(self, limit=None, force=False, should_cancel=None):
            received["detect"] = limit
            return FakeDetectionSummary(dogs=0)

    class LimitedClassifier:
        def classify(self, limit=None, mode=None, should_cancel=None):
            received["classify"] = limit
            return FakeClassificationSummary(classified=0)

    scanner = FakeScanner()

    service = PipelineService(
        scanner,
        LimitedDownloader(),
        LimitedDetector(),
        LimitedClassifier(),
    )

    service.run(limit=25)

    assert scanner.limit == 25

    assert received == {
        "download": 25,
        "detect": 25,
        "classify": 25,
    }


def test_pipeline_passes_force_to_steps():
    received = {}

    class ForcedScanner:
        def scan(self, limit=None, force=False, should_cancel=None, incremental=False):
            received["scan"] = force
            return 0

    class ForcedDownloader:
        def download_pending(self, limit=None, force=False, should_cancel=None):
            received["download"] = force
            return 0

    class ForcedDetector:
        def run(self, limit=None, force=False, should_cancel=None):
            received["detect"] = force
            return FakeDetectionSummary(dogs=0)

    class ForcedClassifier:
        def classify(self, limit=None, mode=None, should_cancel=None):
            received["classify"] = mode == ClassificationMode.ALL
            return FakeClassificationSummary(classified=0)

    service = PipelineService(
        ForcedScanner(),
        ForcedDownloader(),
        ForcedDetector(),
        ForcedClassifier(),
    )

    service.run(force=True)

    assert received == {
        "scan": True,
        "download": True,
        "detect": True,
        "classify": True,
    }


def test_pipeline_force_mode_does_not_batch():
    """force=True reprocesses rows via an unfiltered query with no notion
    of "what's left", so it must run each stage exactly once regardless of
    how much work is reported -- looping would just replay the same rows."""

    downloader = FakeDownloader(count=5000)
    detector = FakeDetector(dogs=5000)
    classifier = FakeClassifier(classified=5000)

    service = PipelineService(
        FakeScanner(),
        downloader,
        detector,
        classifier,
    )

    summary = service.run(force=True)

    assert downloader.calls == 1
    assert detector.calls == 1
    assert classifier.calls == 1

    assert summary.downloaded == 5000
    assert summary.detected == 5000
    assert summary.classified == 5000


def test_pipeline_batches_large_backlog_in_chunks(caplog):
    total = 2 * BATCH_SIZE + 500

    scanner = FakeScanner(scanned=total)
    downloader = PoolDownloader(total)
    detector = PoolDetector(total)
    classifier = PoolClassifier(total)

    service = PipelineService(
        scanner,
        downloader,
        detector,
        classifier,
    )

    with caplog.at_level(logging.INFO, logger="immich_dog_tagger.services.pipeline"):
        summary = service.run()

    assert summary.downloaded == total
    assert summary.detected == total
    assert summary.classified == total

    # Requests BATCH_SIZE each call; the final call finds nothing left and
    # stops the loop without starting another batch.
    assert downloader.limits == [BATCH_SIZE, BATCH_SIZE, BATCH_SIZE, BATCH_SIZE]

    batch_logs = [r.message for r in caplog.records if "batch" in r.message.lower()]

    assert batch_logs == [
        f"Full pipeline batch 1 complete: {BATCH_SIZE}/{total} asset(s) processed this run",
        f"Full pipeline batch 2 complete: {2 * BATCH_SIZE}/{total} asset(s) processed this run",
        f"Full pipeline batch 3 complete: {total}/{total} asset(s) processed this run",
    ]


def test_pipeline_respects_explicit_limit_across_multiple_batches():
    limit = 2 * BATCH_SIZE + 500

    scanner = FakeScanner(scanned=10_000)
    downloader = PoolDownloader(10_000)
    detector = PoolDetector(10_000)
    classifier = PoolClassifier(10_000)

    service = PipelineService(
        scanner,
        downloader,
        detector,
        classifier,
    )

    summary = service.run(limit=limit)

    assert summary.downloaded == limit
    assert summary.detected == limit
    assert summary.classified == limit

    # Stops once `limit` has been requested, even though far more (10,000)
    # was available -- no extra probe batch beyond what `limit` allows.
    assert downloader.limits == [BATCH_SIZE, BATCH_SIZE, 500]


def test_pipeline_small_library_processes_in_a_single_batch(caplog):
    total = 300

    scanner = FakeScanner(scanned=total)
    downloader = PoolDownloader(total)
    detector = PoolDetector(total)
    classifier = PoolClassifier(total)

    service = PipelineService(
        scanner,
        downloader,
        detector,
        classifier,
    )

    with caplog.at_level(logging.INFO, logger="immich_dog_tagger.services.pipeline"):
        summary = service.run()

    assert summary.downloaded == total
    assert summary.detected == total
    assert summary.classified == total

    batch_logs = [r.message for r in caplog.records if "batch" in r.message.lower()]

    assert batch_logs == [
        f"Full pipeline batch 1 complete: {total}/{total} asset(s) processed this run",
    ]


def test_pipeline_reports_numeric_batch_progress():
    # Regression test for issue #103's UI acceptance criterion: the pipeline
    # must surface machine-readable (current, total) progress -- not just
    # human-readable messages -- so a caller can drive a real progress bar
    # (JobProgressReporter.set(current=, total=)) instead of only the
    # stage-label text it showed before.
    total = BATCH_SIZE + 500

    scanner = FakeScanner(scanned=total)
    downloader = PoolDownloader(total)
    detector = PoolDetector(total)
    classifier = PoolClassifier(total)

    service = PipelineService(
        scanner,
        downloader,
        detector,
        classifier,
    )

    progress_updates: list[tuple[int, int]] = []

    service.run(
        on_batch_progress=lambda current, total: progress_updates.append(
            (current, total)
        ),
    )

    # An initial 0/scanned baseline before any batch runs, then current
    # climbing to the full total across batches -- including the final
    # empty probe batch that confirms nothing's left (a harmless repeat of
    # the last value, not a regression).
    assert progress_updates == [
        (0, total),
        (BATCH_SIZE, total),
        (total, total),
        (total, total),
    ]


def test_pipeline_force_mode_still_reports_final_batch_progress():
    # force mode doesn't batch (see test_pipeline_force_mode_does_not_batch)
    # but must still report a final numeric update -- otherwise a forced
    # reprocessing run would leave the UI's progress bar at its initial
    # state for the entire run.
    downloader = FakeDownloader(count=5000)
    detector = FakeDetector(dogs=5000)
    classifier = FakeClassifier(classified=5000)

    service = PipelineService(
        FakeScanner(scanned=0),
        downloader,
        detector,
        classifier,
    )

    progress_updates: list[tuple[int, int]] = []

    service.run(
        on_batch_progress=lambda current, total: progress_updates.append(
            (current, total)
        ),
        force=True,
    )

    # scanned=0 (force's query has no relation to what scan reported), but
    # the total grows to cover what was actually processed rather than
    # staying stuck at 0.
    assert progress_updates == [(0, 0), (5000, 5000)]


def test_pipeline_honors_should_cancel_between_batches():
    # Issue #111: PipelineService.run() checks should_cancel() at the top
    # of its own outer batch loop, so it stops *before* starting a new
    # batch rather than after -- no partial next-batch work is attempted.
    total = 3 * BATCH_SIZE

    scanner = FakeScanner(scanned=total)
    downloader = PoolDownloader(total)
    detector = PoolDetector(total)
    classifier = PoolClassifier(total)

    service = PipelineService(
        scanner,
        downloader,
        detector,
        classifier,
    )

    calls = {"count": 0}

    def should_cancel():
        calls["count"] += 1
        # Let the first two batches through, stop before the third.
        return calls["count"] > 2

    summary = service.run(should_cancel=should_cancel)

    assert summary.downloaded == 2 * BATCH_SIZE
    assert summary.detected == 2 * BATCH_SIZE
    assert summary.classified == 2 * BATCH_SIZE

    # Only two batches were ever requested -- no wasted third call.
    assert downloader.limits == [BATCH_SIZE, BATCH_SIZE]


def test_pipeline_passes_should_cancel_through_to_every_stage():
    received = {}

    class RecordingDownloader:
        def download_pending(self, limit=None, force=False, should_cancel=None):
            received["download"] = should_cancel
            return 0

    class RecordingDetector:
        def run(self, limit=None, force=False, should_cancel=None):
            received["detect"] = should_cancel
            return FakeDetectionSummary(dogs=0)

    class RecordingClassifier:
        def classify(self, limit=None, mode=None, should_cancel=None):
            received["classify"] = should_cancel
            return FakeClassificationSummary(classified=0)

    class RecordingScanner:
        def scan(self, limit=None, force=False, should_cancel=None, incremental=False):
            received["scan"] = should_cancel
            return 0

    def marker():
        return False

    service = PipelineService(
        RecordingScanner(),
        RecordingDownloader(),
        RecordingDetector(),
        RecordingClassifier(),
    )

    service.run(should_cancel=marker)

    assert received == {
        "scan": marker,
        "download": marker,
        "detect": marker,
        "classify": marker,
    }
