import type {
  ReviewItem,
  ReviewQueueStats,
} from "../types/review";
import type { Dog, DogMergeResult, Species } from "../types/dogs";
import type { PipelineJob } from "../types/jobs";
import type { JobOperation } from "../types/jobs";
import type { PipelineSchedule } from "../types/schedules";
import type {
  Diagnostics,
  DerivedDataRepairResult,
  StaleDetectionRepairResult,
} from "../types/diagnostics";
import type { FriendsInFrame, LearningMetrics, PetsPerLibrary, SpeciesTimeline } from "../types/metrics";
import type { LibraryPage, LibrarySort } from "../types/library";
import type {
  ClusterApprovalResult,
  ClusterProposal,
  ClusterSort,
  ReviewGroupsProposal,
} from "../types/clusters";
import type { Settings, TaggingSensitivity } from "../types/settings";
import type { AuthStatus } from "../types/auth";
import type { Health } from "../types/health";
import type {
  InsightCard,
  InsightsSummary,
  PersonCount,
  PlaceCount,
  TopPhoto,
} from "../types/insights";
import type {
  AssetRepairResult,
  DetectionAssignResult,
  PhotoLookupResult,
} from "../types/photoLookup";

/** Dispatched on `window` when the server says the session is missing or expired. */
export const SIGNED_OUT_EVENT = "dogtagger:signed-out";

async function apiFetch(input: string, init?: RequestInit): Promise<Response> {
  const response = await fetch(input, init);

  if (response.status === 401) {
    window.dispatchEvent(new Event(SIGNED_OUT_EVENT));
  }

  return response;
}

export async function getAuthStatus(): Promise<AuthStatus> {
  const response = await fetch("/api/auth/status");

  if (!response.ok) {
    throw new Error("Failed to check sign-in status");
  }

  return response.json();
}

/** Calls `fetch` directly: a 401 here means a wrong password, not an ended session. */
export async function signIn(password: string): Promise<void> {
  const response = await fetch("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password }),
  });

  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(
      typeof body?.detail === "string" ? body.detail : "Couldn't sign in. Try again.",
    );
  }
}

export async function signOut(): Promise<void> {
  const response = await fetch("/api/auth/logout", { method: "POST" });

  if (!response.ok) {
    throw new Error("Couldn't sign out");
  }
}

export type ReviewQuery = {
  unknown?: boolean;
  confidence_below?: number;
  candidate_conflict?: boolean;
  species?: string;
  identity?: string;
  captured_after?: string;
  captured_before?: string;
};

export async function getReview(
  query: ReviewQuery = {},
): Promise<ReviewItem[]> {
  const params = new URLSearchParams();
  params.set("limit", "50");

  if (query.unknown) {
    params.set("unknown", "true");
  }

  if (query.confidence_below !== undefined) {
    params.set(
      "confidence_below",
      query.confidence_below.toString(),
    );
  }

  if (query.candidate_conflict) {
    params.set(
      "candidate_conflict",
      "true",
    );
  }

  if (query.species) {
    params.set("species", query.species);
  }

  if (query.identity) {
    params.set("identity", query.identity);
  }

  if (query.captured_after) {
    params.set("captured_after", query.captured_after);
  }

  if (query.captured_before) {
    params.set("captured_before", query.captured_before);
  }

  const response = await apiFetch(
    `/api/review?${params.toString()}`,
  );

  if (!response.ok) {
    throw new Error("Failed to load review queue");
  }

  return response.json();
}

export type LibraryQuery = {
  identity?: string;
  /** Additional pets ANDed with `identity`: photos containing all of them. */
  alsoIdentities?: string[];
  species?: string;
  reviewed?: boolean;
  captured_after?: string;
  captured_before?: string;
  sort?: LibrarySort;
  limit?: number;
  offset?: number;
};

export async function getLibrary(
  query: LibraryQuery = {},
): Promise<LibraryPage> {
  const params = new URLSearchParams();

  if (query.identity) {
    params.append("identity", query.identity);

    for (const name of query.alsoIdentities ?? []) {
      params.append("identity", name);
    }
  }

  if (query.species) {
    params.set("species", query.species);
  }

  if (query.reviewed !== undefined) {
    params.set("reviewed", String(query.reviewed));
  }

  if (query.captured_after) {
    params.set("captured_after", query.captured_after);
  }

  if (query.captured_before) {
    params.set("captured_before", query.captured_before);
  }

  if (query.sort) {
    params.set("sort", query.sort);
  }

  params.set("limit", String(query.limit ?? 50));
  params.set("offset", String(query.offset ?? 0));

  const response = await apiFetch(`/api/library?${params.toString()}`);

  if (!response.ok) {
    throw new Error("Failed to load library");
  }

  return response.json();
}

/**
 * One classification by id, in the same shape a review-queue item has
 * (v1.11) -- lets the Review page open any photo, not only one already in
 * the active queue (e.g. from the Library's Edit link).
 */
export async function getClassification(
  classificationId: number,
): Promise<ReviewItem> {
  const response = await apiFetch(`/api/classifications/${classificationId}`);

  if (response.status === 404) {
    throw new ClassificationNotFoundError(
      `Classification ${classificationId} not found`,
    );
  }

  if (!response.ok) {
    throw new Error("Failed to load classification");
  }

  return response.json();
}

/** Thrown by getClassification() when the id doesn't exist. */
export class ClassificationNotFoundError extends Error {}

export async function getReviewStats(): Promise<ReviewQueueStats> {
  const response = await apiFetch("/api/review/stats");

  if (!response.ok) {
    throw new Error("Failed to load review stats");
  }

  return response.json();
}

/**
 * Grouped mode (Review tab): the active review queue clustered into
 * visually-similar batches across every identity with pending work, not
 * one pet selected up front -- the queue-wide counterpart of
 * `getPetClusters`. A read: nothing is assigned until a group is approved.
 */
export async function getReviewGroups(sort?: ClusterSort): Promise<ReviewGroupsProposal> {
  const params = new URLSearchParams();

  if (sort) {
    params.set("sort", sort);
  }

  const response = await apiFetch(`/api/review/groups?${params.toString()}`);

  if (!response.ok) {
    throw new Error("Failed to load review groups");
  }

  return response.json();
}

export async function getDogs(options: { includeInactive?: boolean } = {}): Promise<Dog[]> {
  const params = new URLSearchParams();

  if (options.includeInactive === false) {
    params.set("include_inactive", "false");
  }

  const query = params.toString();
  const response = await apiFetch(query ? `/api/dogs?${query}` : "/api/dogs");

  if (!response.ok) {
    throw new Error("Failed to load dogs");
  }

  return response.json();
}

export async function createDog(name: string, species: Species = "dog"): Promise<Dog> {
  const response = await apiFetch("/api/dogs", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ name, species }),
  });

  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const detail = payload?.detail;
    throw new Error(typeof detail === "string" ? detail : "Failed to create dog");
  }

  return response.json();
}

export async function renameDog(id: number, name: string): Promise<Dog> {
  const response = await apiFetch(`/api/dogs/${id}`, {
    method: "PUT",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ name }),
  });

  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const detail = payload?.detail;
    throw new Error(typeof detail === "string" ? detail : "Failed to update dog");
  }

  return response.json();
}

export async function activateDog(id: number): Promise<Dog> {
  const response = await apiFetch(`/api/dogs/${id}/activate`, {
    method: "POST",
  });

  if (!response.ok) {
    throw new Error("Failed to activate dog");
  }

  return response.json();
}

export async function deactivateDog(id: number): Promise<Dog> {
  const response = await apiFetch(`/api/dogs/${id}`, {
    method: "DELETE",
  });

  if (!response.ok) {
    throw new Error("Failed to deactivate dog");
  }

  return response.json();
}

export async function mergeDogs(sourceId: number, targetId: number): Promise<DogMergeResult> {
  const response = await apiFetch(`/api/dogs/${sourceId}/merge`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ target_id: targetId }),
  });

  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const detail = payload?.detail;
    throw new Error(typeof detail === "string" ? detail : "Failed to merge identities");
  }

  return response.json();
}

export async function getJobs(
  limit = 20,
): Promise<PipelineJob[]> {
  const response = await apiFetch(`/api/jobs?limit=${limit}`);

  if (!response.ok) {
    throw new Error("Failed to load jobs");
  }

  return response.json();
}

export async function getJob(id: number): Promise<PipelineJob> {
  const response = await apiFetch(`/api/jobs/${id}`);

  if (!response.ok) {
    throw new Error("Failed to load job");
  }

  return response.json();
}

export async function clearJobHistory(): Promise<{ cleared: number }> {
  const response = await apiFetch("/api/jobs/clear-history", {
    method: "POST",
  });

  if (!response.ok) {
    throw new Error("Failed to clear job history");
  }

  return response.json();
}

export async function getSchedules(): Promise<PipelineSchedule[]> {
  const response = await apiFetch("/api/schedules");

  if (!response.ok) {
    throw new Error("Failed to load schedules");
  }

  return response.json();
}

export async function createSchedule(payload: {
  name: string;
  operation: JobOperation;
  expression: string;
  timezone_name?: string;
  enabled?: boolean;
}): Promise<PipelineSchedule> {
  const response = await apiFetch("/api/schedules", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const detail = payload?.detail;
    throw new Error(typeof detail === "string" ? detail : "Failed to create schedule");
  }

  return response.json();
}

export async function updateSchedule(
  scheduleId: number,
  payload: Partial<PipelineSchedule>,
): Promise<PipelineSchedule> {
  const response = await apiFetch(`/api/schedules/${scheduleId}`, {
    method: "PUT",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const detail = payload?.detail;
    throw new Error(typeof detail === "string" ? detail : "Failed to update schedule");
  }

  return response.json();
}

export async function enableSchedule(scheduleId: number): Promise<PipelineSchedule> {
  const response = await apiFetch(`/api/schedules/${scheduleId}/enable`, {
    method: "POST",
  });

  if (!response.ok) {
    throw new Error("Failed to enable schedule");
  }

  return response.json();
}

export async function disableSchedule(scheduleId: number): Promise<PipelineSchedule> {
  const response = await apiFetch(`/api/schedules/${scheduleId}/disable`, {
    method: "POST",
  });

  if (!response.ok) {
    throw new Error("Failed to disable schedule");
  }

  return response.json();
}

export async function runScheduleNow(scheduleId: number): Promise<PipelineJob> {
  const response = await apiFetch(`/api/schedules/${scheduleId}/run-now`, {
    method: "POST",
  });

  if (!response.ok) {
    throw new Error("Failed to run schedule now");
  }

  return response.json();
}

export async function createJob(
  operation: JobOperation,
  options: { fullScan?: boolean } = {},
): Promise<PipelineJob> {
  const response = await apiFetch("/api/jobs", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      operation,
      start: true,
      // Issue #440: scan/full_pipeline are incremental unless this is set.
      ...(options.fullScan ? { full_scan: true } : {}),
    }),
  });

  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const detail = payload?.detail;
    throw new Error(typeof detail === "string" ? detail : "Failed to create job");
  }

  return response.json();
}

export async function cancelJob(id: number): Promise<PipelineJob> {
  const response = await apiFetch(`/api/jobs/${id}/cancel`, {
    method: "POST",
  });

  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const detail = payload?.detail;
    throw new Error(typeof detail === "string" ? detail : "Failed to cancel job");
  }

  return response.json();
}

/**
 * The pending recommendations for one pet, grouped into clusters of visually
 * similar crops. A read -- nothing is assigned until a cluster is approved.
 */
export async function getPetClusters(
  identity: string,
  species: string,
  sort?: ClusterSort,
): Promise<ClusterProposal> {
  const params = new URLSearchParams();
  params.set("identity", identity);
  params.set("species", species);

  if (sort) {
    params.set("sort", sort);
  }

  const response = await apiFetch(`/api/library/clusters?${params.toString()}`);

  if (!response.ok) {
    throw new Error("Failed to load recommendations");
  }

  return response.json();
}

/**
 * One pet's already-confirmed photos (v1.10), grouped into clusters of
 * visually similar crops -- the confirmed-photo counterpart of
 * `getPetClusters`. A read: nothing is moved until a selection is moved.
 */
export async function getConfirmedClusters(
  identity: string,
  species: string,
  sort?: ClusterSort,
): Promise<ClusterProposal> {
  const params = new URLSearchParams();
  params.set("identity", identity);
  params.set("species", species);

  if (sort) {
    params.set("sort", sort);
  }

  const response = await apiFetch(`/api/library/clusters/confirmed?${params.toString()}`);

  if (!response.ok) {
    throw new Error("Failed to load confirmed photos");
  }

  return response.json();
}

/**
 * Move a selection of `sourceIdentity`'s already-confirmed photos to
 * `targetIdentity` (v1.10) -- the bulk form of the Library's existing
 * per-photo "Correct to..." control.
 */
export async function moveConfirmedPhotos(
  sourceIdentity: string,
  targetIdentity: string,
  species: string,
  classificationIds: number[],
): Promise<ClusterApprovalResult> {
  const response = await apiFetch("/api/library/clusters/move", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      source_identity: sourceIdentity,
      target_identity: targetIdentity,
      species,
      classification_ids: classificationIds,
    }),
  });

  if (!response.ok) {
    throw new Error("Failed to move photos");
  }

  return response.json();
}

/** Assign a pet's identity to every listed photo, as one action. */
export async function approveCluster(
  identity: string,
  species: string,
  classificationIds: number[],
): Promise<ClusterApprovalResult> {
  const response = await apiFetch("/api/library/clusters/approve", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      identity,
      species,
      classification_ids: classificationIds,
    }),
  });

  if (!response.ok) {
    throw new Error("Failed to approve cluster");
  }

  return response.json();
}

/**
 * Assign a *different* pet's identity to every listed photo (issue #166).
 *
 * Same request/response shape as `approveCluster`, but the server does not
 * require the classifier to have proposed this pet for these crops --
 * reassigning to a pet the classifier never put forward for a
 * correctly-clustered group is the point of this action.
 */
export async function reassignCluster(
  identity: string,
  species: string,
  classificationIds: number[],
): Promise<ClusterApprovalResult> {
  const response = await apiFetch("/api/library/clusters/reassign", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      identity,
      species,
      classification_ids: classificationIds,
    }),
  });

  if (!response.ok) {
    throw new Error("Failed to reassign cluster");
  }

  return response.json();
}

/** Set the pet in each listed photo, reviewed or not (issue #437). `null` means Unknown. */
export async function tagPhotos(
  pet: Pick<Dog, "name" | "species"> | null,
  classificationIds: number[],
): Promise<ClusterApprovalResult> {
  const response = await apiFetch("/api/library/tag", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      identity: pet?.name ?? null,
      species: pet?.species ?? null,
      classification_ids: classificationIds,
    }),
  });

  if (!response.ok) {
    throw new Error("Couldn't update the selected photos");
  }

  return response.json();
}

/**
 * Record that every listed photo is *not* this pet (issue #144).
 *
 * Settles no identity: each photo is rescored without the rejected pet
 * and stays pending, so the owner can say who an animal is not without
 * having to say who it is.
 */
export async function rejectCluster(
  identity: string,
  species: string,
  classificationIds: number[],
): Promise<ClusterApprovalResult> {
  const response = await apiFetch("/api/library/clusters/reject", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      identity,
      species,
      classification_ids: classificationIds,
    }),
  });

  if (!response.ok) {
    throw new Error("Failed to reject cluster");
  }

  return response.json();
}

export async function correctClassification(
  classificationId: number,
  identity: string,
): Promise<void> {
  const response = await apiFetch(
    `/api/classifications/${classificationId}/correct`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        identity,
      }),
    },
  );

  if (response.status === 404) {
    throw new ClassificationNotFoundError(
      `Classification ${classificationId} not found`,
    );
  }

  if (!response.ok) {
    throw new Error("Failed to correct classification");
  }
}

export async function correctSpecies(
  classificationId: number,
  species: "dog" | "cat",
): Promise<ReviewItem> {
  const response = await apiFetch(
    `/api/classifications/${classificationId}/species`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        species,
      }),
    },
  );

  if (response.status === 404) {
    throw new ClassificationNotFoundError(
      `Classification ${classificationId} not found`,
    );
  }

  if (!response.ok) {
    throw new Error("Failed to correct species");
  }

  return response.json();
}

/**
 * Reverses the latest identity correction (issue #382), returning the item
 * restored to its pending, predicted state so the queue can show it again.
 */
export async function undoReview(classificationId: number): Promise<ReviewItem> {
  const response = await apiFetch(
    `/api/classifications/${classificationId}/undo-review`,
    {
      method: "POST",
    },
  );

  if (response.status === 404) {
    throw new ClassificationNotFoundError(
      `Classification ${classificationId} not found`,
    );
  }

  if (!response.ok) {
    throw new Error("Failed to undo review");
  }

  return response.json();
}

export async function skipClassification(
  classificationId: number,
): Promise<void> {
  const response = await apiFetch(
    `/api/review/${classificationId}/skip`,
    {
      method: "POST",
    },
  );

  if (response.status === 404) {
    throw new ClassificationNotFoundError(
      `Classification ${classificationId} not found`,
    );
  }

  if (!response.ok) {
    throw new Error("Failed to skip classification");
  }
}

export async function getDiagnostics(): Promise<Diagnostics> {
  const response = await apiFetch("/api/diagnostics");
  if (!response.ok) {
    throw new Error("Failed to load diagnostics");
  }
  return response.json();
}

/**
 * Batch-runs the per-photo Repair action (issue #226) over every currently
 * flagged stale-detection asset (docs/specs/stale-detection-auto-repair.md).
 * Reviewed assets are skipped unless `includeReviewed` is explicitly passed
 * -- repairing one discards its review history, so callers must confirm
 * with the user and show the reviewed-at-risk count before opting in.
 */
export async function repairStaleDetections(
  includeReviewed = false,
): Promise<StaleDetectionRepairResult> {
  const response = await apiFetch(
    `/api/diagnostics/stale-detections/repair?include_reviewed=${includeReviewed}`,
    { method: "POST" },
  );

  if (!response.ok) {
    throw new Error("Failed to repair stale detections");
  }

  return response.json();
}

/**
 * Batch-repairs every currently missing derived file (downloads, crops)
 * flagged by GET /diagnostics.derived_data (docs/specs/broken-crop-auto-repair.md).
 * Repairing a missing crop discards any review history recorded against it
 * -- callers must show `derived_data.reviewed_at_risk` and confirm before
 * calling this.
 */
export async function repairDerivedData(): Promise<DerivedDataRepairResult> {
  const response = await apiFetch("/api/diagnostics/derived-data/repair", {
    method: "POST",
  });

  if (!response.ok) {
    throw new Error("Failed to repair derived data");
  }

  return response.json();
}

export async function getLearningMetrics(): Promise<LearningMetrics> {
  const response = await apiFetch("/api/metrics");
  if (!response.ok) {
    throw new Error("Failed to load learning metrics");
  }
  return response.json();
}

export async function getSpeciesTimeline(species: "dog" | "cat"): Promise<SpeciesTimeline> {
  const response = await apiFetch(`/api/metrics/species-timeline/${species}`);
  if (!response.ok) {
    throw new Error(`Failed to load ${species} timeline`);
  }
  return response.json();
}

export async function getPetsPerLibrary(): Promise<PetsPerLibrary> {
  const response = await apiFetch("/api/metrics/pets-per-library");
  if (!response.ok) {
    throw new Error("Failed to load pets per library");
  }
  return response.json();
}

export async function getFriendsInFrame(): Promise<FriendsInFrame> {
  const response = await apiFetch("/api/metrics/friends-in-frame");
  if (!response.ok) {
    throw new Error("Failed to load friends in frame");
  }
  return response.json();
}

export async function getSettings(): Promise<Settings> {
  const response = await apiFetch("/api/settings");
  if (!response.ok) {
    throw new Error("Failed to load settings");
  }
  return response.json();
}

export async function getHealth(): Promise<Health> {
  const response = await apiFetch("/api/health");
  if (!response.ok) {
    throw new Error("Failed to load health");
  }
  return response.json();
}

export async function getInsightsSummary(identityId: number): Promise<InsightsSummary> {
  const response = await apiFetch(`/api/dogs/${identityId}/insights/summary`);
  if (!response.ok) {
    throw new Error("Failed to load insights summary");
  }
  return response.json();
}

export async function getInsightsPlaces(identityId: number): Promise<PlaceCount[]> {
  const response = await apiFetch(`/api/dogs/${identityId}/insights/places`);
  if (!response.ok) {
    throw new Error("Failed to load places");
  }
  return response.json();
}

export async function getInsightsPeople(identityId: number): Promise<PersonCount[]> {
  const response = await apiFetch(`/api/dogs/${identityId}/insights/people`);
  if (!response.ok) {
    throw new Error("Failed to load people");
  }
  return response.json();
}

export async function getInsightsCards(identityId: number): Promise<InsightCard[]> {
  const response = await apiFetch(`/api/dogs/${identityId}/insights/cards`);
  if (!response.ok) {
    throw new Error("Failed to load insight cards");
  }
  return response.json();
}

export async function getInsightsTopPhotos(
  identityId: number,
  limit = 10,
): Promise<TopPhoto[]> {
  const response = await apiFetch(`/api/dogs/${identityId}/insights/top-photos?limit=${limit}`);
  if (!response.ok) {
    throw new Error("Failed to load top photos");
  }
  return response.json();
}
/** Thrown by getPhotoLookup() when the pasted photo hasn't been scanned by this instance. */
export class PhotoLookupNotFoundError extends Error {}

/**
 * Look up what this instance knows about an Immich photo by its asset id
 * (issue #179) -- the detections/identities/confidences shown for a pasted
 * Immich link.
 */
export async function getPhotoLookup(
  immichAssetId: string,
): Promise<PhotoLookupResult> {
  const response = await apiFetch(
    `/api/photo-lookup/${encodeURIComponent(immichAssetId)}`,
  );

  if (response.status === 404) {
    throw new PhotoLookupNotFoundError(
      "That photo hasn't been scanned by this instance yet.",
    );
  }

  if (!response.ok) {
    throw new Error("Failed to look up photo");
  }

  return response.json();
}

/**
 * Forces one asset back through download/detect/classify (issue #226), for
 * a photo whose detections look stale (predate the EXIF-orientation fix).
 * Discards that asset's current Detection/Crop/CropClassification rows --
 * and, with them, any recorded review history -- so callers should confirm
 * with the user before invoking this.
 */
export async function repairAsset(
  immichAssetId: string,
): Promise<AssetRepairResult> {
  const response = await apiFetch(
    `/api/photo-lookup/${encodeURIComponent(immichAssetId)}/repair`,
    {
      method: "POST",
    },
  );

  if (response.status === 404) {
    throw new PhotoLookupNotFoundError(
      "That photo hasn't been scanned by this instance yet.",
    );
  }

  if (!response.ok) {
    throw new Error("Failed to repair photo");
  }

  return response.json();
}

/**
 * Queue Look harder for one photo (issue #390): Repair with the slower,
 * open-vocabulary detector. Returns the queued job; poll it with getJob().
 */
export async function lookHarder(immichAssetId: string): Promise<PipelineJob> {
  const response = await apiFetch(
    `/api/photo-lookup/${encodeURIComponent(immichAssetId)}/look-harder`,
    {
      method: "POST",
    },
  );

  if (response.status === 404) {
    throw new PhotoLookupNotFoundError(
      "That photo hasn't been scanned by this instance yet.",
    );
  }

  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail ?? "Failed to start Look harder");
  }

  return response.json();
}

/**
 * Map a crop-less detection (issue #261) -- YOLO labeled it outside
 * {dog, cat}, so the pipeline never created a crop for it -- to a species
 * and, optionally, an identity. `identity=null` confirms the species but
 * leaves it Unknown.
 */
export async function assignDetection(
  immichAssetId: string,
  detectionId: number,
  species: "dog" | "cat",
  identity: string | null,
): Promise<DetectionAssignResult> {
  const response = await apiFetch(
    `/api/photo-lookup/${encodeURIComponent(immichAssetId)}/detections/${detectionId}/assign`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ species, identity }),
    },
  );

  if (!response.ok) {
    throw new Error("Failed to map detection to a dog or cat");
  }

  return response.json();
}

/**
 * Give a crop that already exists but was never classified (issue #353,
 * e.g. after Repair) its first species/identity decision -- the crop-ful
 * counterpart of assignDetection() above, which creates the crop too.
 */
export async function assignCrop(
  cropId: number,
  species: "dog" | "cat",
  identity: string | null,
): Promise<DetectionAssignResult> {
  const response = await apiFetch(`/api/crops/${cropId}/assign`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ species, identity }),
  });

  if (!response.ok) {
    throw new Error("Failed to classify crop");
  }

  return response.json();
}

/**
 * Mark a crop-less detection "not a dog or cat" (issue #261), creating its
 * crop in the process -- the crop-less counterpart of markCropNotAnimal(),
 * which needs a crop to already exist.
 */
export async function markDetectionNotAnimal(
  immichAssetId: string,
  detectionId: number,
): Promise<DetectionAssignResult> {
  const response = await apiFetch(
    `/api/photo-lookup/${encodeURIComponent(immichAssetId)}/detections/${detectionId}/not-animal`,
    {
      method: "POST",
    },
  );

  if (!response.ok) {
    throw new Error("Failed to mark detection as not a dog or cat");
  }

  return response.json();
}

/** Flag a Photo Lookup box as not a dog or cat (issue #185). Reversible via unmarkCropNotAnimal(). */
export async function markCropNotAnimal(cropId: number): Promise<void> {
  const response = await apiFetch(`/api/crops/${cropId}/not-animal`, {
    method: "POST",
  });

  if (response.status === 404) {
    throw new CropNotFoundError(`Crop ${cropId} not found`);
  }

  if (!response.ok) {
    throw new Error("Failed to mark detection as not a dog or cat");
  }
}

/** Undo markCropNotAnimal(). */
export async function unmarkCropNotAnimal(cropId: number): Promise<void> {
  const response = await apiFetch(`/api/crops/${cropId}/not-animal`, {
    method: "DELETE",
  });

  if (response.status === 404) {
    throw new CropNotFoundError(`Crop ${cropId} not found`);
  }

  if (!response.ok) {
    throw new Error("Failed to undo not-a-dog-or-cat mark");
  }
}

/**
 * Thrown by markCropNotAnimal()/unmarkCropNotAnimal() when the crop no
 * longer exists -- e.g. a Repair or derived-data repair elsewhere deleted
 * and is re-creating this photo's Detection/Crop/CropClassification rows
 * (issue #226) while a review queue fetched before that still holds the
 * old crop_id in memory (issue #356).
 */
export class CropNotFoundError extends Error {}

/** Change how cautious automatic tagging is (issue #149). */
export async function setTaggingSensitivity(
  sensitivity: TaggingSensitivity,
): Promise<Settings> {
  const response = await apiFetch("/api/settings/tagging-sensitivity", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tagging_sensitivity: sensitivity }),
  });

  if (!response.ok) {
    throw new Error("Failed to update tagging sensitivity");
  }

  return response.json();
}
