from datetime import UTC, datetime

from sqlalchemy.orm import Session

from immich_dog_tagger.enums import PipelineJobStatus, PipelineOperation
from immich_dog_tagger.models import PipelineJob
from immich_dog_tagger.services.jobs import PipelineJobService


def test_jobs_list_returns_recent_jobs(api_client, engine):
    with Session(engine) as session:
        service = PipelineJobService(session)
        service.create_job(operation=PipelineOperation.SCAN)
        service.create_job(operation=PipelineOperation.CLASSIFY)

    response = api_client.get("/jobs")

    assert response.status_code == 200

    jobs = response.json()
    assert len(jobs) == 2
    assert jobs[0]["operation"] == "classify"
    assert jobs[1]["operation"] == "scan"


def test_jobs_get_returns_single_job(api_client, engine):
    with Session(engine) as session:
        service = PipelineJobService(session)
        job = service.create_job(operation=PipelineOperation.SYNC)

    response = api_client.get(f"/jobs/{job.id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["id"] == job.id
    assert payload["operation"] == "sync"
    assert payload["status"] == "pending"


def test_jobs_timestamps_include_utc_offset(api_client, engine):
    with Session(engine) as session:
        job = PipelineJobService(session).create_job(operation=PipelineOperation.SCAN)
        job.started_at = datetime(2026, 1, 1, 12, 0, tzinfo=UTC).replace(tzinfo=None)
        job.completed_at = datetime(2026, 1, 1, 12, 5, tzinfo=UTC).replace(tzinfo=None)
        session.commit()
        job_id = job.id

    payload = api_client.get(f"/jobs/{job_id}").json()

    for field in ("created_at", "started_at", "completed_at"):
        parsed = datetime.fromisoformat(payload[field])
        assert parsed.utcoffset() is not None, field
    assert datetime.fromisoformat(payload["started_at"]) == datetime(
        2026, 1, 1, 12, 0, 0, tzinfo=UTC
    )


def test_jobs_get_missing_returns_404(api_client):
    response = api_client.get("/jobs/999999")

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Job 999999 not found",
    }


def test_jobs_create_persists_job(api_client, engine):
    response = api_client.post(
        "/jobs",
        json={
            "operation": "detect",
            "start": False,
        },
    )

    assert response.status_code == 201

    payload = response.json()
    assert payload["operation"] == "detect"
    assert payload["status"] == "pending"

    with Session(engine) as session:
        job = session.get(PipelineJob, payload["id"])
        assert job is not None
        assert job.operation is PipelineOperation.DETECT


def test_jobs_create_validation_error_for_invalid_operation(api_client):
    response = api_client.post(
        "/jobs",
        json={
            "operation": "not-an-operation",
        },
    )

    assert response.status_code == 422


def test_jobs_create_rejects_learn(api_client):
    # Issue #313: Learn needs an identity and reference directory that this
    # API has no field for, so creating one here would always fail once it
    # ran -- reject it up front instead.
    response = api_client.post(
        "/jobs",
        json={
            "operation": "learn",
        },
    )

    assert response.status_code == 400
    assert "dog-tagger learn" in response.json()["detail"]


def test_jobs_create_with_default_start_triggers_dispatch(api_client):
    response = api_client.post(
        "/jobs",
        json={
            "operation": "scan",
        },
    )

    assert response.status_code == 201
    assert api_client.app.state.fake_job_dispatcher.triggers == 1


def test_jobs_cancel_pending_job(api_client, engine):
    with Session(engine) as session:
        service = PipelineJobService(session)
        job = service.create_job(operation=PipelineOperation.SCAN)

    response = api_client.post(f"/jobs/{job.id}/cancel")

    assert response.status_code == 200
    assert response.json()["status"] == "canceled"

    with Session(engine) as session:
        service = PipelineJobService(session)
        persisted = service.repository.get(job.id)
        assert persisted is not None
        assert persisted.status is PipelineJobStatus.CANCELED


def test_jobs_clear_history(api_client, engine):
    """Issue #12: refreshing after "Clear list" must not bring the cleared
    jobs back -- GET /jobs (what the frontend reloads with) must actually
    exclude them, not just whatever the client happened to filter locally."""
    with Session(engine) as session:
        service = PipelineJobService(session)

        completed = service.create_job(operation=PipelineOperation.SCAN)
        service.start_job(completed)
        service.complete_job(completed)
        completed_id = completed.id

        pending = service.create_job(operation=PipelineOperation.CLASSIFY)
        pending_id = pending.id

    response = api_client.post("/jobs/clear-history")

    assert response.status_code == 200
    assert response.json() == {"cleared": 1}

    remaining = api_client.get("/jobs").json()
    remaining_ids = {job["id"] for job in remaining}

    assert completed_id not in remaining_ids
    assert pending_id in remaining_ids

    # The cleared job still exists server-side -- it's hidden, not deleted.
    direct = api_client.get(f"/jobs/{completed_id}")
    assert direct.status_code == 200


def test_jobs_cancel_running_job_without_checkpoint_conflict(api_client, engine):
    # SYNC does one big commit at the end of its run with no partial
    # checkpoint to preserve, so cancelling it mid-run has never been
    # supported (issue #111) -- Cancel stays PENDING-only for it, same as
    # before this feature existed.
    with Session(engine) as session:
        service = PipelineJobService(session)
        job = service.create_job(operation=PipelineOperation.SYNC)
        service.start_job(job)

    response = api_client.post(f"/jobs/{job.id}/cancel")

    assert response.status_code == 409
    assert response.json() == {
        "detail": "sync jobs cannot be canceled once running",
    }


def test_jobs_cancel_running_cancelable_job_flags_it(api_client, engine):
    # Issue #111: SCAN/DETECT/CLASSIFY/FULL_PIPELINE have an incremental
    # commit checkpoint to roll back to, so a RUNNING job can be flagged for
    # cancellation -- status stays "running" (the job's own execution loop
    # honors the flag and transitions itself), but cancel_requested flips.
    with Session(engine) as session:
        service = PipelineJobService(session)
        job = service.create_job(operation=PipelineOperation.SCAN)
        service.start_job(job)

    response = api_client.post(f"/jobs/{job.id}/cancel")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "running"
    assert body["cancel_requested"] is True

    with Session(engine) as session:
        service = PipelineJobService(session)
        persisted = service.repository.get(job.id)
        assert persisted is not None
        assert persisted.status is PipelineJobStatus.RUNNING
        assert persisted.cancel_requested is True


def test_jobs_cancel_already_terminal_job_conflict(api_client, engine):
    with Session(engine) as session:
        service = PipelineJobService(session)
        job = service.create_job(operation=PipelineOperation.SCAN)
        service.start_job(job)
        service.complete_job(job)

    response = api_client.post(f"/jobs/{job.id}/cancel")

    assert response.status_code == 409
    assert response.json() == {
        "detail": "Job is not pending or running and cannot be canceled",
    }


def test_jobs_create_rejects_look_harder(api_client):
    # Issue #390: Look harder acts on one photo, which this endpoint has no
    # field to name -- Photo Lookup creates it instead.
    response = api_client.post("/jobs", json={"operation": "look_harder"})

    assert response.status_code == 400
    assert "Photo Lookup" in response.json()["detail"]


def test_jobs_create_full_scan_is_stored_and_returned(api_client):
    # Issue #440: Process new photos is incremental unless full_scan is set.
    default = api_client.post(
        "/jobs", json={"operation": "full_pipeline", "start": False}
    ).json()
    full = api_client.post(
        "/jobs",
        json={"operation": "full_pipeline", "start": False, "full_scan": True},
    ).json()

    assert default["full_scan"] is False
    assert full["full_scan"] is True


def test_jobs_create_rejects_full_scan_for_non_scanning_operation(api_client):
    response = api_client.post(
        "/jobs", json={"operation": "reclassify", "start": False, "full_scan": True}
    )

    assert response.status_code == 400
