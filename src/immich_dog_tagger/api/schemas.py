from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field

from immich_dog_tagger.enums import (
    ClusterSort,
    PipelineJobStatus,
    PipelineOperation,
    Species,
    TaggingSensitivity,
)


def _assume_utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


# System timestamps (jobs, schedules, classification passes) are stored as naive
# UTC in state.db. Marking them UTC here makes responses carry an explicit offset,
# so clients render them in the viewer's local time instead of reading them as local.
UtcDatetime = Annotated[datetime, AfterValidator(_assume_utc)]


class ScheduleResponse(BaseModel):
    id: int
    name: str
    operation: PipelineOperation
    expression: str
    timezone_name: str
    enabled: bool
    created_at: UtcDatetime
    updated_at: UtcDatetime
    next_run_at: UtcDatetime | None
    last_run_at: UtcDatetime | None
    last_run_result: str | None
    # The specific account this schedule is pinned to (issue #346), for an
    # account-scoped operation (scan/sync/full_pipeline) only -- None for a
    # local-only operation, and also None for an account-scoped schedule
    # left unpinned, which runs against the default account (see
    # services.accounts.resolve_account).
    account_id: int | None
    account: str | None

    @classmethod
    def from_schedule(cls, schedule):
        return cls(
            id=schedule.id,
            name=schedule.name,
            operation=schedule.operation,
            expression=schedule.expression,
            timezone_name=schedule.timezone_name,
            enabled=schedule.enabled,
            created_at=schedule.created_at,
            updated_at=schedule.updated_at,
            next_run_at=schedule.next_run_at,
            last_run_at=schedule.last_run_at,
            last_run_result=schedule.last_run_result,
            account_id=schedule.account_id,
            account=schedule.account.name if schedule.account else None,
        )


class ScheduleCreateRequest(BaseModel):
    name: str
    operation: PipelineOperation
    expression: str
    timezone_name: str = "UTC"
    enabled: bool = True
    account_id: int | None = None


class ScheduleRunResponse(BaseModel):
    id: int
    operation: PipelineOperation
    status: PipelineJobStatus
    progress_current: int
    progress_total: int | None
    progress_message: str | None
    error_message: str | None
    created_at: UtcDatetime
    started_at: UtcDatetime | None
    completed_at: UtcDatetime | None

    @classmethod
    def from_job(cls, job):
        return cls(
            id=job.id,
            operation=job.operation,
            status=job.status,
            progress_current=job.progress_current,
            progress_total=job.progress_total,
            progress_message=job.progress_message,
            error_message=job.error_message,
            created_at=job.created_at,
            started_at=job.started_at,
            completed_at=job.completed_at,
        )


class ScheduleUpdateRequest(BaseModel):
    name: str | None = None
    operation: PipelineOperation | None = None
    expression: str | None = None
    timezone_name: str | None = None
    enabled: bool | None = None
    # None is a meaningful value here (un-pin the schedule from any specific
    # account), so the route only forwards this when the request body
    # actually included the field -- see request.model_fields_set.
    account_id: int | None = None


class DogResponse(BaseModel):
    id: int
    name: str
    species: Species
    active: bool
    # Same key thumbnail the Friends in Frame metrics use; None when the
    # identity has no eligible crop yet.
    key_crop_id: int | None = None

    @classmethod
    def from_identity(cls, identity, key_crop_id: int | None = None):
        return cls(
            id=identity.id,
            name=identity.name,
            species=identity.species,
            active=identity.is_active,
            key_crop_id=key_crop_id,
        )


class DogCreateRequest(BaseModel):
    name: str
    species: Species = Species.DOG


class DogUpdateRequest(BaseModel):
    name: str


class DogMergeRequest(BaseModel):
    """Absorb the identity in the path into `target_id` (issue #148)."""

    target_id: int


class DogMergeResponse(BaseModel):
    source: DogResponse
    target: DogResponse
    classifications_reassigned: int
    examples_reassigned: int
    examples_discarded: int
    occurrences_reassigned: int


class ClassificationResponse(BaseModel):
    classification_id: int
    crop_id: int
    identity: str | None
    confidence: float
    filename: str


class ReviewPredictionResponse(BaseModel):
    identity: str | None
    similarity: float
    candidates: list[ReviewCandidateResponse]


class ReviewSuggestionResponse(BaseModel):
    identity: str
    similarity: float
    example_id: int
    example_path: str
    captured_at: datetime | None


class CorrectionRequest(BaseModel):
    identity: str


class SpeciesCorrectionRequest(BaseModel):
    species: Species


class ReviewItemResponse(BaseModel):
    classification_id: int
    crop_id: int
    image_url: str
    species: str
    captured_at: datetime | None
    immich_asset_id: str | None
    location: str | None
    # Which configured Immich account this photo belongs to (issue #346),
    # shown alongside captured_at/location wherever those already are --
    # None when the asset predates this feature and hasn't been backfilled
    # (should not happen once AccountService's migration has run, but never
    # crashes a review/library page if it somehow hasn't).
    account: str | None
    not_animal: bool

    prediction: ReviewPredictionResponse
    suggestion: ReviewSuggestionResponse | None
    reason: str

    @classmethod
    def from_item(cls, item):
        return cls(
            classification_id=item.classification_id,
            crop_id=item.crop_id,
            image_url=f"/crops/{item.crop_id}",
            species=item.species,
            captured_at=item.captured_at,
            immich_asset_id=item.immich_asset_id,
            location=item.location,
            account=item.account,
            not_animal=item.not_animal,
            prediction=ReviewPredictionResponse(
                identity=item.prediction.identity,
                similarity=item.prediction.similarity,
                candidates=[
                    ReviewCandidateResponse(
                        identity=candidate.identity,
                        similarity=candidate.similarity,
                        matched_example_id=candidate.matched_example_id,
                    )
                    for candidate in item.prediction.candidates
                ],
            ),
            suggestion=(
                ReviewSuggestionResponse(
                    identity=item.suggestion.identity,
                    similarity=item.suggestion.similarity,
                    example_id=item.suggestion.example_id,
                    example_path=str(item.suggestion.example_path),
                    captured_at=item.suggestion.captured_at,
                )
                if item.suggestion
                else None
            ),
            reason=item.reason,
        )


class ReviewQueueStatsResponse(BaseModel):
    total: int
    reviewed: int
    remaining: int


class LibraryEntryResponse(BaseModel):
    item: ReviewItemResponse
    reviewed: bool
    reviewed_at: datetime | None

    @classmethod
    def from_entry(cls, entry):
        return cls(
            item=ReviewItemResponse.from_item(entry.item),
            reviewed=entry.reviewed,
            reviewed_at=entry.reviewed_at,
        )


class LibraryPageResponse(BaseModel):
    items: list[LibraryEntryResponse]
    total: int
    limit: int
    offset: int

    @classmethod
    def from_page(cls, page):
        return cls(
            items=[LibraryEntryResponse.from_entry(entry) for entry in page.items],
            total=page.total,
            limit=page.limit,
            offset=page.offset,
        )


class ExcludedCandidateResponse(BaseModel):
    """A pooled candidate that could not be clustered, and why."""

    classification_id: int
    crop_id: int
    reason: str


class RecommendationClusterResponse(BaseModel):
    id: int
    size: int
    representative: ReviewItemResponse
    members: list[ReviewItemResponse]
    min_similarity: float
    max_similarity: float
    earliest_captured_at: datetime | None
    latest_captured_at: datetime | None

    @classmethod
    def from_cluster(cls, cluster):
        return cls(
            id=cluster.id,
            size=cluster.size,
            representative=ReviewItemResponse.from_item(cluster.representative),
            members=[ReviewItemResponse.from_item(item) for item in cluster.members],
            min_similarity=cluster.min_similarity,
            max_similarity=cluster.max_similarity,
            earliest_captured_at=cluster.earliest_captured_at,
            latest_captured_at=cluster.latest_captured_at,
        )


class ClusterProposalResponse(BaseModel):
    identity: str
    species: Species
    clusters: list[RecommendationClusterResponse]
    excluded: list[ExcludedCandidateResponse]
    candidate_count: int
    clustered_count: int
    distance_threshold: float
    truncated: bool
    sort: ClusterSort

    @classmethod
    def from_proposal(cls, proposal):
        return cls(
            identity=proposal.identity,
            species=proposal.species,
            clusters=[
                RecommendationClusterResponse.from_cluster(cluster)
                for cluster in proposal.clusters
            ],
            excluded=[
                ExcludedCandidateResponse(
                    classification_id=candidate.classification_id,
                    crop_id=candidate.crop_id,
                    reason=candidate.reason,
                )
                for candidate in proposal.excluded
            ],
            candidate_count=proposal.candidate_count,
            clustered_count=proposal.clustered_count,
            distance_threshold=proposal.distance_threshold,
            truncated=proposal.truncated,
            sort=proposal.sort,
        )


class GroupMismatchResponse(BaseModel):
    """A cluster member whose own top-ranked, time/location-weighted
    prediction is not the group's identity -- see
    docs/specs/review-groups-temporal-spatial-refinement.md. The client
    starts this member deselected and shows `reason` as a badge, the same
    `temporal-mismatch`/`location-mismatch` vocabulary Queue mode already
    uses."""

    classification_id: int
    reason: str


class ReviewGroupResponse(BaseModel):
    """One identity's cluster, carrying the identity/species it belongs to
    so the client can approve/reject it without inferring which pet it's
    for -- unlike `/library/clusters`, which is already scoped to one pet
    by the request, `/review/groups` spans every pet with pending work."""

    identity: str
    species: Species
    cluster: RecommendationClusterResponse
    mismatches: list[GroupMismatchResponse]

    @classmethod
    def from_group(cls, group):
        return cls(
            identity=group.identity,
            species=group.species,
            cluster=RecommendationClusterResponse.from_cluster(group.cluster),
            mismatches=[
                GroupMismatchResponse(
                    classification_id=mismatch.classification_id,
                    reason=mismatch.reason,
                )
                for mismatch in group.mismatches
            ],
        )


class ReviewGroupsProposalResponse(BaseModel):
    groups: list[ReviewGroupResponse]
    identity_count: int
    truncated_identities: bool
    sort: ClusterSort

    @classmethod
    def from_proposal(cls, proposal):
        return cls(
            groups=[ReviewGroupResponse.from_group(group) for group in proposal.groups],
            identity_count=proposal.identity_count,
            truncated_identities=proposal.truncated_identities,
            sort=proposal.sort,
        )


class ClusterApprovalRequest(BaseModel):
    identity: str
    species: Species
    # The owner's explicit selection (issue #142), never a cluster id the
    # server would expand into a membership list of its own.
    classification_ids: list[int] = Field(min_length=1)


class ClusterMoveRequest(BaseModel):
    """
    Move a selection of one pet's already-*confirmed* photos to a different
    pet (v1.10). Response reuses `ClusterApprovalResponse` -- same shape,
    same accounting -- since a move is one ordinary correction per member,
    same as an approval or reassignment.
    """

    source_identity: str
    target_identity: str
    species: Species
    classification_ids: list[int] = Field(min_length=1)


class LibraryTagRequest(BaseModel):
    """
    Set the pet in each photo the owner selected in the Library (issue #437). A null
    `identity` sets them to Unknown; otherwise `species` is required, since a dog and a cat
    can share a name.
    """

    identity: str | None
    species: Species | None = None
    classification_ids: list[int] = Field(min_length=1)


class ClusterRejectionRequest(BaseModel):
    """
    Same shape as an approval (issue #144): the owner's explicit selection,
    and the pet it is not.
    """

    identity: str
    species: Species
    classification_ids: list[int] = Field(min_length=1)


class ApprovalSkipResponse(BaseModel):
    classification_id: int
    reason: str


class ClusterApprovalResponse(BaseModel):
    identity: str | None
    applied: int
    skipped: int
    skips: list[ApprovalSkipResponse]

    @classmethod
    def from_summary(cls, summary):
        return cls(
            identity=summary.identity,
            applied=summary.applied,
            skipped=summary.skipped,
            skips=[
                ApprovalSkipResponse(
                    classification_id=skip.classification_id,
                    reason=skip.reason,
                )
                for skip in summary.skips
            ],
        )


class ReviewCandidateResponse(BaseModel):
    identity: str
    similarity: float
    matched_example_id: int


class JobCreateRequest(BaseModel):
    operation: PipelineOperation
    start: bool = True
    # For an account-scoped operation (scan/sync/full_pipeline) only, issue
    # #346 -- omitted (or on a local-only operation, where it's ignored)
    # resolves to the default account at run time, matching a schedule with
    # no account_id set.
    account_id: int | None = None
    # scan/full_pipeline only (issue #440): list every Immich asset and
    # reconcile deletions instead of scanning incrementally.
    full_scan: bool = False


class ClassificationPassResponse(BaseModel):
    id: int
    status: str
    classifier_version: str
    threshold: float
    eligible_count: int
    confident_count: int
    needs_review_count: int
    unknown_count: int
    changed_count: int
    labeled_example_count: int | None
    review_queue_size: int | None
    error_message: str | None
    started_at: UtcDatetime
    completed_at: UtcDatetime | None

    @classmethod
    def from_summary(cls, summary):
        return cls(
            id=summary.id,
            status=summary.status,
            classifier_version=summary.classifier_version,
            threshold=summary.threshold,
            eligible_count=summary.eligible_count,
            confident_count=summary.confident_count,
            needs_review_count=summary.needs_review_count,
            unknown_count=summary.unknown_count,
            changed_count=summary.changed_count,
            labeled_example_count=summary.labeled_example_count,
            review_queue_size=summary.review_queue_size,
            error_message=summary.error_message,
            started_at=summary.started_at,
            completed_at=summary.completed_at,
        )


class SpeciesMetricsResponse(BaseModel):
    species: str
    eligible_count: int
    confident_count: int
    unknown_count: int
    reviewed_count: int
    labeled_example_count: int
    coverage: float | None

    @classmethod
    def from_species_metrics(cls, species_metrics):
        return cls(
            species=species_metrics.species,
            eligible_count=species_metrics.eligible_count,
            confident_count=species_metrics.confident_count,
            unknown_count=species_metrics.unknown_count,
            reviewed_count=species_metrics.reviewed_count,
            labeled_example_count=species_metrics.labeled_example_count,
            coverage=species_metrics.coverage,
        )


class DetectionCoverageResponse(BaseModel):
    scanned_count: int
    processed_count: int
    with_dog_count: int
    with_dog_rate: float | None
    with_cat_count: int
    with_cat_rate: float | None
    awaiting_detection_count: int
    unprocessable_count: int

    @classmethod
    def from_detection_coverage(cls, coverage):
        return cls(
            scanned_count=coverage.scanned_count,
            processed_count=coverage.processed_count,
            with_dog_count=coverage.with_dog_count,
            with_dog_rate=coverage.with_dog_rate,
            with_cat_count=coverage.with_cat_count,
            with_cat_rate=coverage.with_cat_rate,
            awaiting_detection_count=coverage.awaiting_detection_count,
            unprocessable_count=coverage.unprocessable_count,
        )


class SpeciesTimelinePointResponse(BaseModel):
    label: str
    counts: dict[str, int]

    @classmethod
    def from_point(cls, point):
        return cls(label=point.label, counts=point.counts)


class SpeciesTimelineResponse(BaseModel):
    species: str
    identities: list[str]
    points: list[SpeciesTimelinePointResponse]

    @classmethod
    def from_timeline(cls, timeline):
        return cls(
            species=timeline.species,
            identities=timeline.identities,
            points=[
                SpeciesTimelinePointResponse.from_point(point)
                for point in timeline.points
            ],
        )


class LibraryPetCountsResponse(BaseModel):
    library: str
    dogs_detected: int
    dogs_identified: int
    cats_detected: int
    cats_identified: int

    @classmethod
    def from_counts(cls, counts):
        return cls(
            library=counts.library,
            dogs_detected=counts.dogs_detected,
            dogs_identified=counts.dogs_identified,
            cats_detected=counts.cats_detected,
            cats_identified=counts.cats_identified,
        )


class PetsPerLibraryResponse(BaseModel):
    libraries: list[LibraryPetCountsResponse]

    @classmethod
    def from_libraries(cls, libraries):
        return cls(
            libraries=[LibraryPetCountsResponse.from_counts(item) for item in libraries]
        )


class FriendNodeResponse(BaseModel):
    id: int
    name: str
    species: Species
    image_count: int
    key_crop_id: int | None


class FriendEdgeResponse(BaseModel):
    a_id: int
    b_id: int
    count: int


class FriendsInFrameResponse(BaseModel):
    nodes: list[FriendNodeResponse]
    edges: list[FriendEdgeResponse]

    @classmethod
    def from_friends(cls, friends):
        return cls(
            nodes=[
                FriendNodeResponse(
                    id=node.id,
                    name=node.name,
                    species=node.species,
                    image_count=node.image_count,
                    key_crop_id=node.key_crop_id,
                )
                for node in friends.nodes
            ],
            edges=[
                FriendEdgeResponse(a_id=edge.a_id, b_id=edge.b_id, count=edge.count)
                for edge in friends.edges
            ],
        )


class LearningMetricsResponse(BaseModel):
    eligible_count: int
    reviewed_count: int
    labeled_example_count: int
    confident_count: int
    needs_review_count: int
    unknown_count: int
    coverage: float | None
    review_rate: float | None
    unknown_rate: float | None
    review_queue_size: int
    no_review_needed_count: int
    automation_rate: float | None
    last_reclassification: ClassificationPassResponse | None
    pass_history: list[ClassificationPassResponse]
    by_species: list[SpeciesMetricsResponse]
    detection_coverage: DetectionCoverageResponse

    @classmethod
    def from_metrics(cls, metrics):
        return cls(
            eligible_count=metrics.eligible_count,
            reviewed_count=metrics.reviewed_count,
            labeled_example_count=metrics.labeled_example_count,
            confident_count=metrics.confident_count,
            needs_review_count=metrics.needs_review_count,
            unknown_count=metrics.unknown_count,
            coverage=metrics.coverage,
            review_rate=metrics.review_rate,
            unknown_rate=metrics.unknown_rate,
            review_queue_size=metrics.review_queue_size,
            no_review_needed_count=metrics.no_review_needed_count,
            automation_rate=metrics.automation_rate,
            last_reclassification=(
                ClassificationPassResponse.from_summary(metrics.last_reclassification)
                if metrics.last_reclassification
                else None
            ),
            pass_history=[
                ClassificationPassResponse.from_summary(summary)
                for summary in metrics.pass_history
            ],
            by_species=[
                SpeciesMetricsResponse.from_species_metrics(species_metrics)
                for species_metrics in metrics.by_species
            ],
            detection_coverage=DetectionCoverageResponse.from_detection_coverage(
                metrics.detection_coverage
            ),
        )


class JobResponse(BaseModel):
    id: int
    operation: PipelineOperation
    status: PipelineJobStatus
    progress_current: int
    progress_total: int | None
    progress_message: str | None
    error_message: str | None
    cancel_requested: bool
    created_at: UtcDatetime
    started_at: UtcDatetime | None
    completed_at: UtcDatetime | None
    account_id: int | None
    account: str | None
    # The one photo a per-photo job acts on (issue #390's look_harder).
    target_immich_asset_id: str | None = None
    # Issue #440: True when a scan/full_pipeline job ran a full scan.
    full_scan: bool = False

    @classmethod
    def from_job(cls, job):
        return cls(
            id=job.id,
            operation=job.operation,
            status=job.status,
            progress_current=job.progress_current,
            progress_total=job.progress_total,
            progress_message=job.progress_message,
            error_message=job.error_message,
            cancel_requested=job.cancel_requested,
            created_at=job.created_at,
            started_at=job.started_at,
            completed_at=job.completed_at,
            account_id=job.account_id,
            account=job.account.name if job.account else None,
            target_immich_asset_id=job.target_immich_asset_id,
            full_scan=job.full_scan,
        )


class AccountResponse(BaseModel):
    """
    A configured Immich account/library (issue #346) -- name only, never the
    API key, matching the existing convention that `immich_api_key` is
    write-only from the app's perspective.
    """

    id: int
    name: str
    # False once the account is removed or renamed in configuration (issue
    # #432): its photos stay in state.db and remain visible, but nothing can
    # be fetched or synced from Immich for it.
    configured: bool = True
    # False for a removed account and for one set to `"enabled": false` (issue
    # #434): its photos leave Review, and scan/sync skip it.
    active: bool = True

    @classmethod
    def from_account(cls, account, configured: bool = True):
        return cls(
            id=account.id,
            name=account.name,
            configured=configured,
            active=account.is_active,
        )

    @classmethod
    def from_accounts(cls, accounts, configured_names: set[str]):
        return [
            cls.from_account(account, account.name in configured_names)
            for account in accounts
        ]


class SettingsResponse(BaseModel):
    immich_url: str
    immich_external_url: str
    scanned_image_count: int
    version: str
    # How cautious automatic tagging is (issue #149). Owner-editable, so
    # unlike the rest of this response it lives in state.db rather than the
    # environment.
    tagging_sensitivity: TaggingSensitivity
    # Configured accounts (issue #346) -- always exactly one ({"default"})
    # for a legacy single-key deployment, so this list appearing with one
    # entry is not itself a signal anything changed.
    accounts: list[AccountResponse] = []


class TaggingSensitivityRequest(BaseModel):
    tagging_sensitivity: TaggingSensitivity


class PlaceCountResponse(BaseModel):
    label: str
    city: str | None
    state: str | None
    country: str | None
    count: int

    @classmethod
    def from_place_count(cls, place):
        return cls(
            label=place.label,
            city=place.city,
            state=place.state,
            country=place.country,
            count=place.count,
        )


class PersonCountResponse(BaseModel):
    label: str
    person_id: str
    name: str | None
    count: int

    @classmethod
    def from_person_count(cls, person):
        return cls(
            label=person.label,
            person_id=person.person_id,
            name=person.name,
            count=person.count,
        )


class TimelineEntryResponse(BaseModel):
    asset_id: int
    immich_asset_id: str
    captured_at: datetime | None
    city: str | None
    state: str | None
    country: str | None
    confidence: float
    source: str

    @classmethod
    def from_timeline_entry(cls, entry):
        return cls(
            asset_id=entry.asset_id,
            immich_asset_id=entry.immich_asset_id,
            captured_at=entry.captured_at,
            city=entry.city,
            state=entry.state,
            country=entry.country,
            confidence=entry.confidence,
            source=entry.source,
        )


class TopPhotoResponse(BaseModel):
    asset_id: int
    immich_asset_id: str
    crop_id: int
    captured_at: datetime | None
    clarity: float

    @classmethod
    def from_top_photo(cls, photo):
        return cls(
            asset_id=photo.asset_id,
            immich_asset_id=photo.immich_asset_id,
            crop_id=photo.crop_id,
            captured_at=photo.captured_at,
            clarity=photo.clarity,
        )


class InsightCardResponse(BaseModel):
    slug: str
    title: str
    value: str
    subtext: str | None
    category: str

    @classmethod
    def from_card(cls, card):
        return cls(
            slug=card.slug,
            title=card.title,
            value=card.value,
            subtext=card.subtext,
            category=card.category,
        )


class InsightsSummaryResponse(BaseModel):
    identity_id: int
    identity_name: str
    identity_species: Species
    total_photos: int
    first_seen: datetime | None
    last_seen: datetime | None
    photos_by_year: dict[int, int]
    favorite_photo_count: int

    @classmethod
    def from_summary(cls, summary):
        return cls(
            identity_id=summary.identity_id,
            identity_name=summary.identity_name,
            identity_species=summary.identity_species,
            total_photos=summary.total_photos,
            first_seen=summary.first_seen,
            last_seen=summary.last_seen,
            photos_by_year=summary.photos_by_year,
            favorite_photo_count=summary.favorite_photo_count,
        )


class PhotoLookupDetectionResponse(BaseModel):
    detection_id: int
    x1: int
    y1: int
    x2: int
    y2: int
    species: str
    crop_id: int | None
    classification_id: int | None
    identity: str | None
    confidence: float | None
    not_animal: bool
    detector: str


class PhotoLookupResponse(BaseModel):
    asset_id: int
    immich_asset_id: str
    captured_at: datetime | None
    latitude: float | None
    longitude: float | None
    country: str | None
    state: str | None
    city: str | None
    # Which configured Immich account this photo belongs to (issue #346),
    # shown alongside the other photo details above.
    account: str | None
    detections: list[PhotoLookupDetectionResponse]
    # Whether the "Look harder" detector can run in this install (issue #390).
    look_harder_available: bool = False

    @classmethod
    def from_lookup(cls, lookup, look_harder_available: bool = False):
        return cls(
            asset_id=lookup.asset_id,
            immich_asset_id=lookup.immich_asset_id,
            captured_at=lookup.captured_at,
            latitude=lookup.latitude,
            longitude=lookup.longitude,
            country=lookup.country,
            state=lookup.state,
            city=lookup.city,
            account=lookup.account,
            detections=[
                PhotoLookupDetectionResponse(
                    detection_id=detection.detection_id,
                    x1=detection.x1,
                    y1=detection.y1,
                    x2=detection.x2,
                    y2=detection.y2,
                    species=detection.species,
                    crop_id=detection.crop_id,
                    classification_id=detection.classification_id,
                    identity=detection.identity,
                    confidence=detection.confidence,
                    not_animal=detection.not_animal,
                    detector=detection.detector,
                )
                for detection in lookup.detections
            ],
            look_harder_available=look_harder_available,
        )


class DetectionAssignRequest(BaseModel):
    """
    `identity=None` maps the detection to `species` but leaves it Unknown --
    "confirm the species, decide the identity later" -- the same meaning
    `None` already carries for `POST /classifications/{id}/correct`.
    """

    species: Species
    identity: str | None = None


class DetectionAssignResponse(BaseModel):
    crop_id: int
    classification_id: int | None

    @classmethod
    def from_crop(cls, crop):
        return cls(
            crop_id=crop.id,
            classification_id=(
                crop.classification.id if crop.classification is not None else None
            ),
        )


class StaleDetectionRepairResponse(BaseModel):
    repaired: int
    skipped_reviewed: int
    failed: int
    removed: int

    @classmethod
    def from_summary(cls, summary):
        return cls(
            repaired=summary.repaired,
            skipped_reviewed=summary.skipped_reviewed,
            failed=summary.failed,
            removed=summary.removed,
        )


class DerivedDataRepairResponse(BaseModel):
    downloads_repaired: int
    crops_repaired: int
    examples_removed: int
    failed: int
    total_repaired: int

    @classmethod
    def from_summary(cls, summary):
        return cls(
            downloads_repaired=summary.downloads_repaired,
            crops_repaired=summary.crops_repaired,
            examples_removed=summary.examples_removed,
            failed=summary.failed,
            total_repaired=summary.total_repaired,
        )


class AssetRepairResponse(BaseModel):
    asset_id: int
    immich_asset_id: str
    status: str
    detections: int
    dogs: int
    cats: int
    classified: int
    message: str
    captured_at: datetime | None
    latitude: float | None
    longitude: float | None
    country: str | None
    state: str | None
    city: str | None

    @classmethod
    def from_result(cls, result):
        return cls(
            asset_id=result.asset_id,
            immich_asset_id=result.immich_asset_id,
            status=result.status.value,
            detections=result.detections,
            dogs=result.dogs,
            cats=result.cats,
            classified=result.classified,
            message=result.message,
            captured_at=result.captured_at,
            latitude=result.latitude,
            longitude=result.longitude,
            country=result.country,
            state=result.state,
            city=result.city,
        )


class SignInRequest(BaseModel):
    password: str = Field(max_length=1024)


class AuthStatusResponse(BaseModel):
    #: False when no password is configured, in which case everyone counts as signed in.
    required: bool
    signed_in: bool
