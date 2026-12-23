# Current Status: history through v1.57.0

> Archived. This file no longer changes. For later releases, see the
> [changelog](../../CHANGELOG.md); for current work, see [status.md](../status.md).

## Completed
- #440 Process new photos scans incrementally by default; Full sync (`--full` on the CLI) lists every photo and reconciles deletions
- #438 Repair applies rotation, crop and mirror edits made in Immich; every photo download asks Immich for the edited rendition
- #434 Photos from a removed or `"enabled": false` account leave Review; accounts can be disabled in `config.json`
- #432 Photos from an account removed from configuration stay visible in Review, Library and Metrics; Settings and `/accounts` flag the account as removed from configuration
- #430 Photo Lookup image, Repair, manual assignment and Look harder use the photo's owning Immich account
- Detection pipeline
- Classification pipeline
- Review queue API
- React review interface
- Correction workflow
- Skip workflow
- Review action tracking
- API hardening and review service-boundary cleanup
- Learning and review statistics
- DT-0901 through DT-0944 (job system, scheduling, backup/recovery, production validation, dynamic dog management -- v0.9.0 through v0.9.4)
- DT-1000 v1.0.0 architecture audit
- DT-1004 centralized nearest-neighbor classifier policy
- DT-1001 reclassification service/job
- DT-1003 review-to-example ground-truth hardening (fixed a real leakage defect)
- DT-1005 job lifecycle/idempotency/recovery for Reclassify
- DT-1002 + DT-1006 Reclassify action and Learning Progress dashboard
- DT-1007 pipeline/correction lifecycle logging
- DT-1008 scale validation (fixed two N+1 defects; documented gap: no literal 30k-image run performed in this environment)
- DT-1009 end-to-end review-driven learning loop test suite
- DT-1010 v1.0 user and operator documentation (docs/workflow.md)
- DT-1011 v1.0.0 release validation (see docs/validation/v1.0.0/DT-1011-release-validation.md)
- DT-1103 dedicated Metrics tab, next to Mission Control
- DT-1101 per-pass labeled-example-count/review-queue-size snapshots
- DT-1102 reconciled review-queue metric and prominent automation-rate metric
- DT-1104 visual style foundations: blue accent tokens, validated status/categorical palette,
  sidebar navigation shell, stat-tile primitive
- DT-1105 rolled the visual style out to all four pages, including Metrics' donut and trend
  charts
- DT-1106 UX review follow-ups: destructive-button contrast fix, relative "last updated" time,
  Mission Control next-action banner, Metrics automation trend delta
- DT-1107 moved dog management to its own `/dogs` page and sidebar tab
- DT-1108 consolidated Metrics' trend section into one dual-axis Progress Over Time chart
- DT-1109 fixed a 500 on `POST /classifications/{id}/correct` (raw ORM object with a binary
  embedding column was reaching FastAPI's JSON encoder)
- DT-1110 cat support alongside dogs: species-scoped identities and crops, species-scoped
  nearest-neighbor classification, unified dog+cat review queue with per-item species-scoped
  identity chooser, species-aware Immich album naming (also fixed a same-name-cross-species
  album-collision bug in `SyncService.sync()`), per-species Learning Progress breakdown, and a
  backward-compatible additive migration for existing dog-only projects
- DT-1111 show each photo's own capture date next to its prediction/confidence everywhere a
  classification is shown (Review page and the review export text), plumbed through
  Crop -> Detection -> Asset with no N+1 query regression
- DT-1112 searchable, paginated Library page (new `/library` route and sidebar tab) showing every
  classified photo, reviewed and unreviewed alike, filterable by identity/species/reviewed-status/
  capture-date range -- the existing `/review` queue is unchanged
- DT-1113 identity correction control on each Library entry (reuses the existing
  `POST /classifications/{id}/correct` endpoint), plus the real fix underneath it: a new
  `SyncedAsset` table tracks each asset's last-synced `(species, identity)` membership so
  `SyncService.sync()` can detect and remove stale Immich album membership after a correction --
  previously an asset corrected from one identity to another stayed in both albums forever, since
  `sync_identity()` only ever added
- DT-1115 fixed a production bug: `review_queue_stats().remaining` (behind the Mission Control
  banner and sidebar "Review" badge) counted every unreviewed classification including
  confidently-classified ones, so it could claim "N images need review" while the actual `/review`
  queue was empty -- it now reuses `review_queue_count()`, the same definition `/metrics` already
  used, so `remaining` matches what `/review` actually returns everywhere it's surfaced
- DT-1114 date-aware classification: `IdentityClassifier.classify()` takes the crop's own capture
  date and flags (never silently excludes) a candidate whose match falls outside that identity's
  optional owner-set active date range (`Identity.active_from`/`active_until`, editable from the
  Dogs & Cats page via a new `set_active_range`/`PUT /dogs/{id}/active-range`), surfaced as a new
  `date-conflict` review/library reason; fails open with zero behavior change for crops with no
  capture date or identities with no range set (**superseded by v1.5, see below**)
- DT-1116 fixed [GitHub issue #12](https://github.com/bradreimer/immich-dog-tagger/issues/12):
  "Clear list" in Job Queue > History only cleared frontend state, so a refresh brought every job
  straight back -- `PipelineJob` gained a `visible` flag, `POST /jobs/clear-history` hides
  (never deletes) finished jobs server-side, and `GET /jobs` excludes them by default; pending/
  running jobs are never hidden
- DT-1117 fixed [GitHub issue #11](https://github.com/bradreimer/immich-dog-tagger/issues/11):
  Sync producing fewer Immich albums than expected had no explanation anywhere -- `PipelineJobRunner`
  was discarding every job's own final status message (not sync-specific; affected every
  operation) in favor of a generic "\<operation\> completed", and `SyncService.sync()` had no
  accounting for classifications it skipped (low confidence / unidentified / a missing
  detection-asset chain that could previously abort an entire sync run on one bad row). Job
  completion messages now survive, and a sync that skips anything says how many and why.
- DT-1118 fixed a production-blocking bug found while preparing for a first full-library scan:
  `ImmichClient.list_assets()` called Immich's paginated `/api/search/metadata` endpoint exactly
  once and never followed its `nextPage` cursor, so `scan` silently discovered only the first 1000
  assets in any library and stopped -- no error, no warning. It now loops until `nextPage` is
  exhausted, so a full scan sees the entire library regardless of size; single-page libraries are
  unaffected.

- #99 fixed scan/download stability: `Scanner.scan()` and `Downloader.download_pending()` each
  called `session.commit()` exactly once, after processing every asset in the run, so a failure
  anywhere in a large run discarded all progress back to the run's start. Both now commit every
  1000 assets (rolling back and re-raising with the failing asset id and how many were already
  committed if a batch commit itself fails), so a mid-run failure leaves fewer than 1000 assets to
  redo -- the next scan/download retries only those. `Downloader` also widened its per-asset error
  handling from `ImmichDownloadError` only to any unexpected exception (disk I/O, unwrapped
  network errors), so one bad asset no longer aborts the rest of the batch. Follow-up: a plain
  (non-force) `download_pending()` now also retries `DOWNLOAD_FAILED` assets, not just `PENDING`
  ones -- previously a transient failure (e.g. a timeout) left an asset stuck forever unless
  someone remembered to pass `--force`, which redownloads everything rather than just what's
  missing.
- #103 batched full-pipeline runs: `PipelineService.run()` (the `full_pipeline` job driving "run
  pipeline") now downloads/detects/classifies in chunks of 1000 assets rather than running each
  stage to completion across the entire library before the next starts, so a first-time run
  against a large library produces reviewable crops after the first ~1000 assets instead of only
  once everything has finished (`force=True` reprocessing still runs as a single unbatched pass,
  since its query has no status filter to advance through on repeated calls). Each completed batch
  now also logs a `Full pipeline batch N complete: count/total asset(s) processed this run` line
  via the standard logger; fixed alongside this that INFO-level `logger.info(...)` calls
  throughout the app (this one and pre-existing ones in scanner/downloader/classification/
  scheduler) were being silently dropped everywhere -- neither `api/app.py` (served via uvicorn
  per `docker-compose.yml`) nor `cli.py`'s `main()` configured a root logging handler, so nothing
  below WARNING ever reached `docker logs`. Both now call `logging.basicConfig(level=logging.INFO)`
  on startup.
- #83 Settings tab showing the configured Immich URL and scanned-image count (read-only;
  `GET /api/settings` never returns `immich_api_key`)
- #91 v1.5.0 automatic temporal-recency classification: removed DT-1114's manual owner-set
  `Identity.active_from`/`active_until` range entirely (schema, API, Dogs & Cats page UI) and
  replaced it with continuous per-example weighting -- `SimilarityScorer` scores each candidate
  example by how closely its own `captured_at` aligns with the photo being classified (Gaussian
  decay, ~1 year scale, fail-open on a missing date, floor so a lone identity's old examples still
  win with nothing closer-in-time to compete against), and `IdentityClassifier` ranks/selects by
  that weighted score while still reporting each winning match's true, unweighted cosine
  similarity as confidence. The `date-conflict` review/library reason is now `temporal-mismatch`.
  See [docs/specs/v1.5-automatic-temporal-classification.md](../specs/v1.5-automatic-temporal-classification.md)
  and [ADR-003](../adr/ADR-003-automatic-temporal-recency-classification.md).
- #94 v1.6.0 Pet Insights: a new `PetOccurrence` fact table, materialized as a side effect of AUTO
  classification/review correction/reclassification settling an identity for a crop; `Asset`
  gained cached location/people/favorite fields sourced from the same Immich response the scanner
  already fetches; `InsightsService` computes summary/timeline/places/people at read time
  (never stored as a conclusion -- see [ADR-004](../adr/ADR-004-pet-occurrence-observations.md));
  read-only `GET /api/dogs/{id}/insights/*` endpoints; a per-dog Insights page in the UI; and
  `immich-dog-tagger backfill-occurrences` for existing libraries. See
  [docs/specs/v1.6-pet-insights.md](../specs/v1.6-pet-insights.md).
- #104 fixed `detect`/`classify` holding state.db's write lock for the duration of the entire run:
  `DetectionService.run()` and `ClassificationService.classify()` each committed exactly once,
  after processing every eligible asset/crop, so a large run (minutes of YOLO inference or
  embedding+classification work) blocked every other reader -- the API's review/jobs/schedules
  endpoints and the background scheduler tick -- with an immediate `database is locked` error for
  as long as it ran. Both now commit every batch (1000 assets for detect, 500 crops for classify,
  matching scanner/downloader's existing #99 convention and PetOccurrenceService.sync_all's
  existing batch size respectively), rolling back and re-raising if a batch fails so a mid-run
  failure -- and the caller's own failure-status commit, which shares the same session -- can't
  silently persist a still-uncommitted straggler batch. The SQLite engine also now sets a
  30-second `busy_timeout`, so any connection that does land on a brief lock window waits for it
  to clear instead of failing instantly.
- #107 fixed a follow-up to #104: batching `detect`/`classify` commits and adding a 30-second
  `busy_timeout` shrank the write-lock window but didn't remove it -- a full pipeline run's
  `Downloader.download_pending()` and `ClassificationService.classify()` still hold an implicit
  read transaction open across a whole batch of slow per-item work (an HTTP download, an embedding
  pass), and that window can exceed 30 seconds, so a concurrent write (e.g. creating a dog/cat from
  the UI) still failed with `database is locked`. `create_database()` now sets `state.db` to
  SQLite's WAL journal mode (plus its recommended `synchronous=NORMAL` companion) via a
  `sqlalchemy` `"connect"` event listener, so readers and a writer can proceed concurrently instead
  of contending for the same single lock; the existing `busy_timeout` remains as the safety net for
  writer-vs-writer contention.
- #110 v1.7.0 Pluginable Insight Providers: `InsightProvider` protocol + explicit
  `INSIGHT_PROVIDERS` registry (`services/insights/providers.py`); `services/insights.py` split
  into a package (`aggregations.py`, `providers.py`, `service.py`), with the favourite-place/
  favourite-human/Immich-favorite-count logic previously inline in `InsightsService.summary()`
  reorganized onto shared aggregation helpers the providers also use -- a behavior-preserving
  refactor, `InsightsService.summary()`'s signature and response shape unchanged; new read-only
  `GET /api/dogs/{id}/insights/cards` endpoint and a `DogInsightsPage` card grid rendering
  whatever's registered, so future providers need no endpoint or frontend change; a first new
  provider landed as proof, `TotalPhotosMilestoneProvider` (a round-number confirmed-photo-count
  Milestone, e.g. "1000th confirmed photo"). See
  [docs/specs/v1.7-pluginable-insights.md](../specs/v1.7-pluginable-insights.md) and
  [ADR-005](../adr/ADR-005-insight-provider-plugin-architecture.md).
- #111 cancel a running pipeline job: the Job Queue's Cancel action previously only worked on a
  `PENDING` job (`PipelineJobService.cancel_job()` rejected anything else), and no Cancel button
  existed in the UI at all, for any status. `PipelineJob` gained a `cancel_requested` flag (status
  stays `RUNNING` while a cancellation is pending, not a new status value, so `has_running_job()`/
  the dispatcher/the scheduler need no changes); `cancel_job()` now sets it for a `RUNNING` job via
  an atomic `UPDATE ... WHERE status='RUNNING'` (closing a TOCTOU race against the job finishing
  concurrently) for the operations with an incremental commit checkpoint to roll back to --
  scan/detect/classify/full_pipeline; `embed`/`learn`/`sync` have no partial checkpoint to preserve
  and stay `PENDING`-only, same as before. A `should_cancel` callable is threaded down to each
  service's existing batch-commit checkpoint; on a hit, the uncommitted slice since the last commit
  is rolled back and only the already-committed counts are kept, and `PipelineJobRunner._run()`
  finalizes the job as `CANCELED` (a new `finish_canceled_job()`, not `complete_job()`) once its
  handler returns having honored the flag. `DetectionService`/`ClassificationService`'s
  commit-checkpoint size is also reduced (1000/500 -> 50/25): SQLite allows only one writer at a
  time even under #107's WAL mode, and a GPU/CPU-bound batch that large could hold that lock for
  minutes, well past a concurrent Cancel click's 30-second `busy_timeout` budget.
  `ClassificationService.classify()` is also restructured to select/embed/commit in internal
  chunks rather than embedding its whole selection up front, so an unlimited standalone Classify
  job has a cancellation checkpoint at all. Also fixed alongside this: `DetectionService` deleted
  each asset's cached original file immediately per-asset, before that asset's batch committed --
  a cancellation (or any mid-batch failure) rolling back the tail of a batch could leave an asset
  reverted to `DOWNLOADED` with its cache file already gone, permanently stuck since
  `download_pending()` only re-fetches `PENDING`/`DOWNLOAD_FAILED` assets; the unlink is now
  deferred until the batch actually commits.
- #117 highlight the predicted identity button on the review page: `item.prediction.identity` is
  now threaded through `ReviewCard` -> `ReviewActions` -> `IdentityChooser`, and the
  `IdentityChooser` button matching the prediction renders with the app's existing filled
  (`default`) button variant plus a star icon, while the rest use `outline` -- the same
  selected/unselected visual language already used for the review queue's filter buttons, so no
  new accent color was introduced.

- [#116](https://github.com/bradreimer/immich-dog-tagger/issues/116) explicit dog/cat species
  correction on the Review page: YOLO occasionally mixes up dogs and cats, and `Crop.species` was
  previously set once at crop-creation time with no way to fix it afterward. New
  `POST /classifications/{id}/species` endpoint and
  `ClassificationCorrectionService.correct_species()` rescore the crop's already-stored embedding
  against the corrected species' reference pool via `IdentityClassifier` (no re-download/
  re-embedding), forget any stale learning example filed under the wrong species
  (`Learner.forget_image`), and deliberately write no `ReviewAction` -- a species change doesn't
  decide an identity, so recording one would make `ReviewQueryService.review_queue_count()` treat
  the item as already reviewed and drop it from the active queue while still effectively
  unclassified. Also fixed a latent inconsistency this feature would otherwise have exposed:
  `services/metrics.py`'s per-species Learning Progress breakdown grouped by `Detection.label`
  (the detector's raw, possibly-wrong output) instead of `Crop.species` (the corrected,
  authoritative value) -- the two always matched before this feature existed, so it was invisible
  until species became correctable. Review page gained two distinctly colored "Dog"/"Cat" buttons
  (reusing the existing validated categorical chart palette, not new colors) alongside the
  existing identity chooser. See
  [docs/specs/species-correction.md](../specs/species-correction.md).

- [#125](https://github.com/bradreimer/immich-dog-tagger/issues/125) show the running app version
  in the sidebar footer and on the Settings page, so a maintainer can tell what release they're on
  without checking `pyproject.toml` or a container tag. Added
  `immich_dog_tagger.version.get_version()` (reads installed package metadata via
  `importlib.metadata`) as the single source of truth, replacing the separate hardcoded
  `version="1.6.0"` literal previously passed to the `FastAPI(...)` constructor. Surfaced via the
  existing `/health` response (sidebar, fetched once on mount) and a new `version` field on
  `SettingsResponse` (Settings page's existing `/settings` fetch). Also added `afterEach(cleanup)`
  to the Vitest setup, a latent gap from the framework's initial setup that only surfaced once a
  test file asserted DOM uniqueness/absence across multiple tests.

- [#128](https://github.com/bradreimer/immich-dog-tagger/issues/128) "View in Immich" link on the
  Review page, on the same line as the review-reason badge and the capture date, so an ambiguous
  crop can be checked against the full original photo without leaving the app to hunt for it by
  date. `ReviewItem`/`ReviewItemResponse` now carry the crop's `immich_asset_id` (read from the
  already-eager-loaded Crop -> Detection -> Asset chain, so no extra query), and the link is built
  client-side by `immichAssetUrl()` from the `immich_url` the Settings endpoint already exposes --
  no image data or metadata leaves the local deployment. Fails open the same way `captured_at`
  does: no configured Immich URL or no asset behind the crop simply renders no link.

- [#129](https://github.com/bradreimer/immich-dog-tagger/issues/129) fixed the Insights page's
  "Most photographed place" and "Most often photographed with" tiles (and the Places/People
  cards) always being blank: `ImmichClient.list_assets()` posted to
  `/api/search/metadata` without `withExif`/`withPeople`, which Immich gates `exifInfo` and
  `people` behind, so every asset parsed to `latitude=None`/`city=None`/`people=()` and the
  location/people cache #94 added to `Asset` never held anything. `isFavorite` (a top-level,
  ungated field) worked throughout, which is why only the place/person facts were affected. No
  schema change: existing libraries pick the data up on their next `scan`, which already refreshes
  cached location/people/favorite for assets it has seen before.
- #132 browser-facing Immich URL split out from the API URL: `IMMICH_URL` was doing double duty
  as both the address the backend calls Immich at and the base for the "View in Immich" deep link
  handed to the browser (#130), so a Docker-internal `IMMICH_URL` produced a link the reviewer's
  browser couldn't resolve. New optional `IMMICH_EXTERNAL_URL` supplies the browser-facing base and
  falls back to `IMMICH_URL` when unset, so single-address deployments are unchanged;
  `GET /api/settings` now returns both and the Settings page shows them separately

- [#134](https://github.com/bradreimer/immich-dog-tagger/issues/134) fixed the Overview tab warning
  "1 stuck job(s) -- manual recovery may be required." for every job the moment it was started:
  `GET /diagnostics` classified *any* `RUNNING`/`PENDING` job as stuck, with no staleness test at
  all, so the warning fired on healthy work and cleared only when the job finished. `PipelineJob`
  gained a `heartbeat_at` liveness column (additive migration, left NULL for existing rows so a
  job's real age survives via `last_activity_at`'s `started_at`/`created_at` fallback), stamped
  when a job starts and refreshed by every progress report -- the job's own commit checkpoints,
  never an extra mid-batch write a service might still roll back. A new
  `job_recovery.find_stuck_jobs()` reports only jobs idle past `STUCK_JOB_IDLE_THRESHOLD` (1 hour),
  and never a `PENDING` job queued behind a `RUNNING` one, which is just waiting its turn; the
  Overview warning now names the threshold and each job's idle time instead of asserting
  stuckness. Fixed alongside it: `services/job_dispatcher.py` carried a Python 2
  `except RuntimeError, ValueError:` clause -- a `SyntaxError` that took down the whole FastAPI app,
  since `api/dependencies.py` imports the dispatcher at import time.

- [#137](https://github.com/bradreimer/immich-dog-tagger/issues/137) fixed crops being rotated and
  cut from the wrong region of the photo: the detector and the crop writer decoded the same file
  into two different coordinate spaces. Pillow ignores the EXIF `Orientation` tag (274) and returns
  the raw stored pixels, while ultralytics decodes a path through OpenCV, which applies it -- so
  for any photo not tagged `Orientation=1` (most phone photos), YOLO returned boxes in the upright
  frame and `CropWriter` applied them to the unrotated buffer. Rotation was the visible symptom;
  the crop also came from the wrong part of the photo, and `OpenClipEmbedder` embedded the result
  into the learned reference set. This is also the root cause of the out-of-bounds detection boxes
  in #88 -- a swapped width/height is exactly what produced them, and #88's clamping treated the
  symptom. New `images.open_upright()` is now the single decoding path for detection, cropping, and
  embedding: it applies `ImageOps.exif_transpose` (all eight orientations, including the mirrored
  2/4/5/7) and registers the `pi-heif` opener, which nothing in `src/` did -- HEIC decoding had
  been working only because ultralytics monkeypatches `PIL.Image.open` globally. `YOLODetector`
  now decodes through it and passes the image to `model.predict()` rather than handing over a
  path, so detector and cropper agree for every supported format including the HEIC fallback path,
  where ultralytics uses Pillow and would otherwise have disagreed. Existing crops and embeddings
  are deliberately not rewritten; the remediation path is documented in docs/workflow.md section 7
- #140 v1.8.0 FR-1 Library scoped to one pet: the Library's species and identity filters became a
  selection step -- a species chooser (Dogs / Cats / All species) plus a pet chooser listing the
  active identities -- backed by a `LibraryWorkspaceProvider` context so the clustering, sorting,
  and approval stories under #139 read the same selection rather than a filter row's local state.
  Changing species clears a pet that no longer applies (no stale dog selected under Cats), every
  selection change still resets pagination, the flat "all photos" view keeps its review-status and
  capture-date filters and pagination unchanged, and a library with no identities configured points
  the owner at Dogs & Cats instead of showing a blank chooser. No API change: `GET /api/library`
  already accepted `identity` and `species`. See
  [docs/specs/v1.8-library-approval-workspace.md](../specs/v1.8-library-approval-workspace.md).
- #146 v1.8.0 FR-8 detection coverage on the Metrics tab: a new **Library Coverage** card whose
  denominator is photos detection has finished with, not the crops it produced -- so photos that
  yielded no crop (the population a missed pet hides in), photos awaiting detection, and photos that
  could not be processed are each visible as their own count instead of being absent from every
  existing figure. Two fixed aggregate queries, pinned by a query-count assertion on the endpoint;
  the existing automation-rate/confident-coverage definitions are unchanged and pinned by a
  regression test. Deliberately labeled coverage, never accuracy or recall -- there is no ground
  truth for photos detection never flagged. See
  [docs/specs/v1.8-library-approval-workspace.md](../specs/v1.8-library-approval-workspace.md).
- #148 merge two identities (v1.8 FR-10): `DogService.merge_dogs()` absorbs one identity into
  another -- every `CropClassification` naming the source (scoped to crops of the merged species,
  since `identity` is a bare name and names are unique per species) is re-pointed at the target,
  the source's `EmbeddingExample` rows are re-filed onto it (dropping any whose crop path the
  target already holds, the same one-animal-per-crop invariant `Learner` maintains), and its
  `PetOccurrence` rows follow. `ReviewAction` history is deliberately not rewritten: a merge
  re-attributes derived state, not the record of who decided what. Cross-species merges are
  rejected outright (DT-1110's dog-"Max"/cat-"Max" distinction). The source is left as a
  deactivated tombstone rather than deleted, and the merge itself is recorded in a new
  `identity_merges` provenance table, since a bulk re-attribution can't be read back off the rows
  it touched. Writes commit in bounded batches (the #104/#107 lock-contention class of bug), and
  Immich albums reconcile on the next sync through the existing DT-1113 `SyncedAsset` stale-
  membership diff -- the merge deliberately leaves those rows alone so sync can see them as stale.
  New `POST /dogs/{id}/merge` and a two-step, destructive-styled, confirmed merge control on the
  Dogs & Cats page
- #141 cluster recommendations and approve a cluster in one action (v1.8 FR-2/FR-3): the Library's
  selected pet now gets its pending recommendations grouped into clusters of visually similar crops,
  each approvable in one click. `RecommendationClusterService` pools the unreviewed classifications
  where the pet is the accepted identity *or* a stored candidate, and groups them with
  agglomerative average-linkage clustering over cosine distance (new `clustering.py`), computed on
  demand -- a read that writes nothing, proposes groupings only, and never touches `policy.py`'s
  thresholds. Each cluster reports a representative crop (the medoid), member count, confidence
  range (the *pet's* similarity, not the top candidate's) and capture-date range; crops with no
  stored embedding are reported as excluded rather than crashing the pass; the pool is capped at 500
  and says when it capped. `ClusterApprovalService` applies an approval as N ordinary corrections
  through `ClassificationCorrectionService.correct()` -- same `ReviewAction` rows, same
  `EmbeddingExample` provenance, same next-sync album reconciliation (DT-1113) -- committing in
  batches of 25 so a mid-approval failure leaves committed progress, and reporting applied/skipped
  counts with a reason per skip (DT-1117's accounting convention). Approving changes no Immich
  state; albums reconcile on the next operator-triggered sync (ADR-006). New
  `GET /library/clusters` and `POST /library/clusters/approve`, and a Recommendations panel on the
  Library page
- #142 per-photo selection within a recommendation cluster (v1.8 FR-4): a cluster is no longer
  all-or-nothing. Every member is a toggle, members start selected (deselecting the odd photo out
  is the exception path, so the common case stays one click), select-all/select-none and a
  "N of M selected" count sit beside the approve control, and the control names what it will apply
  to ("Approve 14 photos") instead of just "Approve". Deselecting everything disables approve, and
  an empty list is refused by both the schema and `ClusterApprovalService` rather than read as
  "approve the cluster". The approval submits the explicit selected ids and the server never
  re-derives membership from them -- and it now validates each id against the same pool rule that
  produced the cluster, so an id the classifier never proposed this pet for is skipped as
  `not-recommended` rather than silently labelled (the boundary check a stale page or a
  hand-written request has to hit). The selection itself is a generic `useSelection` hook outside
  the Library feature: this is the app's first multi-select, the flat library grid is the next
  caller, and it stores *deselections* so a list that grows keeps its new members selected and a
  changed list resets rather than carrying a stale selection across pets. No new keyboard
  vocabulary -- members are real toggle controls, so `useReviewKeyboard.ts` stays the app's only
  keymap
- #143 sort clusters and photos by capture date or confidence (v1.8 FR-5): `RecommendationCluster
  Service.clusters()` takes a `sort` (`captured_asc`, `captured_desc`, `confidence_desc` --
  default, `confidence_asc`) that orders both the cluster list and each cluster's members from the
  data already eager-loaded for review/library items -- no per-row lookup, no added query
  regardless of pool size. A cluster's date key is its newest member for descending and its oldest
  for ascending; its confidence key is its strongest member for descending and its weakest for
  ascending. Photos and clusters with no capture date sort last under both date directions rather
  than first or dropped, and a classification-id tiebreak keeps equal confidences or equal dates
  from reordering between identical requests. Clustering, pooling, and the pool cap are unaffected
  -- `sort` only reorders the response. `GET /library/clusters` takes the same `sort` query param
  and echoes it back on the response; a new "Sort" control on the Library page's Recommendations
  panel drives it, defaulting to "Surest first". The review queue's own triage ordering is
  untouched
- #164 fixed a production bug: opening the Library tab for a dog with hundreds of pending photos
  rendered every returned cluster's representative image plus up to 11 member thumbnails as plain
  `<img>` tags with no lazy-loading, firing dozens of simultaneous `GET /crops/{id}` requests that
  exhausted the shared SQLAlchemy connection pool (default `QueuePool` size 5 + overflow 10) and
  took down crop loading app-wide (review workspace, other dogs) for up to the 30s pool timeout.
  `ClusterCard.tsx`'s thumbnails now set `loading="lazy"`/`decoding="async"` so only on-screen
  images fetch eagerly, and `create_database()`'s engine pool is sized for a thumbnail burst
  (`pool_size=20`, `max_overflow=20`) with a short `pool_timeout=5` so genuine overflow fails fast
  instead of stalling every other crop request
- [#167](https://github.com/bradreimer/immich-dog-tagger/issues/167) removed the Timeline card
  from the per-dog Insights page: it duplicated the summary/Places data (first/last seen, location
  breakdown) as a flat, unsorted list of dates and place names with no actionable link. Frontend
  only -- `DogInsightsPage.tsx` no longer calls `getInsightsTimeline`, and the now-unused
  `getInsightsTimeline`/`TimelineEntry` were removed from `lib/api.ts`/`types/insights.ts`. The
  read-only `GET /api/dogs/{id}/insights/timeline` endpoint and `InsightsService` method are
  unchanged, pending a separate decision on whether to remove them too
- #166 a third path on each cluster card alongside Approve/"Not `<pet>`": a "Not `<identity>`?
  Assign to" picker lets the owner settle the selection on a specific different pet in one action
  when the cluster is correctly grouped but the proposed identity is wrong, instead of rejecting it
  back into the pending queue and hoping the right pet gets recommended for it later. Discovered
  along the way: `#142`'s "not-recommended" pool guard on `ClusterApprovalService.approve()` -- by
  design, refuses any identity the classifier never proposed for a crop -- would have silently
  skipped every member of a genuine reassignment, since the whole point is picking a pet that was
  never a candidate. Rather than reuse `approve()`, a new `reassign()` method and
  `POST /library/clusters/reassign` route apply the identical write (one ordinary correction per
  member, same batching/skip accounting) with only that one guard lifted; every other check
  (existing pet, no double-write over an existing review, matching species, duplicate/unbounded
  ids) is unchanged. The picker only lists active pets of the cluster's species, excluding the pet
  already selected on the panel
- [#171](https://github.com/bradreimer/immich-dog-tagger/issues/171) added a "Top photos"
  thumbnail grid to the per-dog Insights page: the identity's 10 highest-confidence confirmed
  photos, ordered by `PetOccurrence.confidence` descending (tiebreak occurrence id ascending). New
  `InsightsService.top_photos()` follows the existing "ranked collection" pattern
  (`timeline`/`places`/`people`) rather than the single-fact `InsightProvider` mechanism, per
  v1.6's own note that ranked collections don't fit that shape. New read-only
  `GET /api/dogs/{id}/insights/top-photos` endpoint (`limit` query param, default/max 10);
  `docs/specs/v1.6-pet-insights.md` amended with the new requirement/acceptance criterion.
- [#174](https://github.com/bradreimer/immich-dog-tagger/issues/174) fixed a production bug: a
  Reclassify job queued by #149's auto-reclassify-after-review (and a job created by
  `POST /schedules/{id}/run-now`, e.g. manually re-running a Full Pipeline schedule) stayed
  `PENDING` forever. `PipelineJobService.create_job()` only inserts the row -- only two things ever
  start a pending job: the cron scheduler (only for jobs tied to a `PipelineSchedule`, which
  neither of these has) and `PipelineJobDispatcher.trigger()` (previously called only from the
  manual `POST /jobs` "start" flow used by the Jobs page). `AutoReclassifyService.request()` and
  `run_schedule_now()` now call `dispatcher.trigger()` after creating the job, same as the Jobs
  page path; the scheduler's own cron-driven dispatch is untouched (still runs synchronously via
  the runner, never through the dispatcher)
- [#179](https://github.com/bradreimer/immich-dog-tagger/issues/179) added Photo Lookup: paste an
  Immich photo link into a new `/photo-lookup` page and see that exact photo with a colored box
  over each detected dog/cat, labeled with its predicted identity and confidence, with the option
  to correct a wrong one in place -- the reverse of #128's "View in Immich" link. New read-only
  `GET /photo-lookup/{immich_asset_id}` (detections/crops/classifications for an `Asset` looked up
  by Immich asset id) and `GET /photo-lookup/{immich_asset_id}/image` (fetches the original photo
  live from Immich via the existing server-side API key, since the pipeline deletes its local
  cached original once detection completes, per
  [docs/specs/storage-lifecycle-cleanup.md](../specs/storage-lifecycle-cleanup.md); see
  [#206](https://github.com/bradreimer/immich-dog-tagger/issues/206) and
  [#213](https://github.com/bradreimer/immich-dog-tagger/issues/213) for why it's decoded/re-encoded
  server-side rather than proxied as-is); correction reuses
  the existing `POST /classifications/{id}/correct` endpoint rather than a new write path. See
  [docs/specs/photo-lookup.md](../specs/photo-lookup.md).
- [#181](https://github.com/bradreimer/immich-dog-tagger/issues/181) v1.9.0 automatic
  spatial-proximity classification: the same idea v1.5.0's temporal weighting introduced, applied
  to location instead of capture date. `EmbeddingExample` gained a denormalized
  `latitude`/`longitude` snapshot (mirroring `captured_at`); `SimilarityScorer` now also computes a
  `spatial_weight` (Gaussian decay over haversine distance, ~2km scale, fail-open when a coordinate
  is missing on either side, floor so a lone identity's far-away examples still win with nothing
  closer-in-distance to compete against); `IdentityClassifier` ranks/selects candidates by
  `similarity * temporal_weight * spatial_weight` while still reporting each winning match's true,
  unweighted cosine similarity as confidence. A new `location-mismatch` review/library reason is
  checked alongside the existing `temporal-mismatch` (temporal takes precedence when both fire).
  See [docs/specs/v1.9-automatic-spatial-classification.md](../specs/v1.9-automatic-spatial-classification.md)
  and [ADR-007](../adr/ADR-007-automatic-spatial-proximity-classification.md).
- [#183](https://github.com/bradreimer/immich-dog-tagger/issues/183) v1.10.0 Pet Album Browsing:
  closes the "flat library grid" loose thread v1.8.0 left behind by bringing its
  similarity-clustering-with-confidence and multi-select-and-move treatment to a pet's
  already-*confirmed* photos, not only its pending recommendations. `ConfirmedClusterService`
  subclasses `RecommendationClusterService`, overriding only the pool query (confirmed --
  identity matches and a `ReviewAction` exists -- rather than unreviewed), so every clustering/
  sorting/excluded-candidate behavior is inherited unchanged. `ClusterApprovalService.move()` is
  the write: the confirmed-photo counterpart of `reassign()`, refusing a classification unless it
  is already confirmed as the claimed source pet (the opposite guard from `approve()`/
  `reassign()`'s "already-reviewed" refusal) -- the bulk form of the Library's existing per-photo
  "Correct to..." control, same `ClassificationCorrectionService.correct()` provenance. New
  `GET /library/clusters/confirmed` and `POST /library/clusters/move`, reusing the existing
  `ClusterProposalResponse`/`ClusterApprovalResponse` schemas. `ClusterCard` gained optional
  `onApprove`/`onReject` (omitted entirely for the confirmed view, which has no approve/reject
  concept) and configurable reassignment copy (`reassignPrompt`/`reassignVerb`/
  `reassignBusyLabel`/`representativeAlt`), so the new `ConfirmedClusterPanel` reuses it rather
  than duplicating the cluster-card UI. See
  [docs/specs/v1.10-pet-album-browsing.md](../specs/v1.10-pet-album-browsing.md).
- [#185](https://github.com/bradreimer/immich-dog-tagger/issues/185) Photo Lookup gained an option
  to mark a detected box as "not a dog or cat" -- a YOLO false positive, distinct from a species or
  identity mistake. `Crop` gained a `not_animal` flag (mirrors how `species` already lives there);
  `FalsePositiveService.mark()`/`unmark()` toggle it, with new `POST`/`DELETE
  /crops/{crop_id}/not-animal` endpoints. #186 (same-day follow-up, reported by an owner using the
  feature) fixed the first cut's real bug: marking only set the flag and left the classification
  untouched, so a marked photo still showed "Confirmed as &lt;Dog&gt;" in Library and stayed in that
  dog's Immich album through sync. Marking now also settles the classification to Unknown through
  `ClassificationCorrectionService.correct(classification_id, None)` -- the same write path Review/
  Library corrections already use -- which drops it from the review queue, the dog's Immich album
  (next sync), the owner's Insights, and the reference set if it was ever learned as an example. See
  [docs/specs/photo-lookup.md](../specs/photo-lookup.md)'s addendum.
- [#191](https://github.com/bradreimer/immich-dog-tagger/issues/191) fixed HEIC crops still coming
  out rotated relative to Immich after [#137](https://github.com/bradreimer/immich-dog-tagger/issues/137)'s
  EXIF-orientation fix -- a distinct defect in the same function, specific to HEIC (the default
  iPhone capture format). pi-heif's Pillow plugin resets the Orientation tag to `1` in its own
  decoded `info["exif"]` as soon as it opens a HEIC file, without rotating the pixel data to match;
  the real value survives only under the non-standard `image.info["original_orientation"]` key.
  `open_upright()` read orientation via `image.getexif()` -- what `ImageOps.exif_transpose()` reads
  -- which for HEIC always reported `1`, so orientation correction silently no-opped on every
  HEIC photo not shot in landscape, even on assets processed by the fixed pipeline. `open_upright()`
  now copies `info["original_orientation"]` into the Exif tag before transposing, when present; a
  no-op for every other format, since only pi-heif populates that key. Verified against real decoded
  HEIC fixtures (`tests/fixtures/heic_*.heic`, one per orientation value) rather than a synthetic
  in-memory image -- the bug only manifests once pi-heif has actually decoded a HEIC container.
- [#196](https://github.com/bradreimer/immich-dog-tagger/issues/196) v1.11.0 Library as a
  browse-and-correct catalogue: reverts the Library page's primary UI from v1.8.0's identity-first
  species/pet-selector-and-cluster-approval workspace back to a flat, independently filterable
  (species/pet/reviewed-status/capture-date-range, each a `<select>` or date input), sortable
  (capture date or confidence, applied in SQL before `LIMIT`/`OFFSET` so ordering holds across
  pagination, not just within one page), paginated (50/page) thumbnail grid with a per-photo
  details panel (name, species, confidence, capture date, location, review status, View in Immich,
  View in Photo Lookup, and an Edit link) -- see
  [ADR-008](../adr/ADR-008-library-flat-browse-workspace.md) for why. The cluster-approval backend
  (`RecommendationClusterService`, `ConfirmedClusterService`, `ClusterApprovalService`,
  `/library/clusters*`) is deliberately not removed, only no longer reachable from the Library
  page's UI. The Review page now also accepts an optional `?classification_id=` query param
  (backed by a new `GET /classifications/{id}`) to edit any one classification directly -- the
  Library details panel's Edit link -- rendered with the same `ReviewCard` correction surface but
  no queue chrome (no Skip, no Previous/Next-through-queue, no filter buttons, no progress bar);
  `/review` with no param is unchanged. `ReviewCard` also gained a "Not a dog or cat" toggle
  (reusing the existing `POST`/`DELETE /crops/{crop_id}/not-animal` endpoints from issue #185),
  available in both the queue and the new single-item mode. `ReviewItem`/`ReviewItemResponse`
  gained `location` (derived from the cached `Asset.city`/`state`/`country` fields issue #94/#129
  already populate) and `not_animal`. See
  [docs/specs/v1.11-library-browse-and-correct.md](../specs/v1.11-library-browse-and-correct.md).
- [#198](https://github.com/bradreimer/immich-dog-tagger/issues/198) reconnected FR-11's
  `UndetectedPanel` ("Photos with no detected pet") to `LibraryPage.tsx`. An earlier commit
  (`b39415c`) had removed its import and render call, reasoning the manual-tagging workflow
  "isn't needed," but never updated the spec or this file to match -- both still (correctly)
  describe FR-11 as shipped, and the backend (`/api/undetected`, `ManualTagService`, sync
  integration) and the component's own tests were left in place. The panel was reachable only
  from its own test file with nothing rendering it in the app; that was an unreviewed regression,
  not a followed-through product decision, so it is restored rather than removed. Landing after
  #196's flat-catalogue rewrite (which explicitly called this panel "unrelated and untouched"),
  `LibraryPage` now shows it whenever the pet filter is empty rather than only when a
  workspace-style `selectedPet` was unset, and a new `LibraryPage.test.tsx` case asserts it renders
  there and disappears once a pet filter is chosen, so a future refactor that drops it again fails a
  test instead of shipping silently.
- [#200](https://github.com/bradreimer/immich-dog-tagger/issues/200) descoped FR-11 for good: the
  manual-rescue workflow for photos the detector missed is removed, not just unreachable from the
  UI as `b39415c` left it before #198 restored it. Removed end-to-end: `UndetectedPanel` and its
  test, the render call in `LibraryPage.tsx` (and `LibraryPage.test.tsx`'s coverage of it, now
  asserting the section never renders), the frontend API client functions (`getUndetectedAssets`/
  `tagUndetectedAsset`/`untagUndetectedAsset`) and `types/undetected.ts`, the `/undetected` router
  (`api/routes/manual_tags.py`), `ManualTagService` (`services/manual_tags.py`), the
  `get_manual_tag_service` dependency, and the `UndetectedAsset*`/`ManualAssetTag*` response
  schemas. `ManualAssetTag` the SQLAlchemy model and `sync.py`'s use of it are deliberately left in
  place -- no new rows can be created once the API above is gone, but a photo tagged before this
  change keeps reaching its pet's Immich album rather than losing a correction that already
  happened; dropping that table would be a destructive schema change for existing installs this
  change doesn't need. Separately confirmed (and locked in with a new regression test,
  `test_detection_removes_cached_original_when_nothing_detected`) that `DetectionService.run()`
  already deletes a processed asset's cached original from `cache_dir` whenever a `crop_writer` is
  configured, regardless of whether any dog/cat was actually detected -- so a non-pet photo was
  already being dropped from the download cache; only the UI/API surface needed removing.
- [#206](https://github.com/bradreimer/immich-dog-tagger/issues/206) fixed the Photo Lookup image
  preview being a broken icon for any HEIC-original photo in Chromium/Firefox (Safari can decode
  HEIC natively, which masked the bug there). `GET /photo-lookup/{immich_asset_id}/image`
  previously proxied Immich's `/api/assets/{id}/original` bytes through as-is, with a media type
  derived from the asset's stored extension -- so a HEIC original was served with
  `Content-Type: image/heic`, which no standard browser can render inline. It switched to calling
  `ImmichClient.download_asset_preview()`, Immich's own full-resolution preview endpoint
  (`GET /api/assets/{id}/thumbnail?isThumb=false`), which Immich always transcodes to JPEG
  regardless of the original's format. **Superseded by #213** (below): that preview is generated by
  a transcoding pipeline independent of this app's own decoding, and isn't guaranteed to agree with
  it on orientation, which is what actually broke the overlay boxes.
- [#213](https://github.com/bradreimer/immich-dog-tagger/issues/213) fixed Photo Lookup's overlay
  boxes (the colored rectangles over each detected dog/cat, added by #179) silently disappearing or
  drifting out of alignment -- a regression from #206 above. `Detection.x1/y1/x2/y2` are computed
  against an `open_upright()`-decoded image (`src/immich_dog_tagger/images.py`, the same EXIF-
  orientation-corrected decode the detector/cropper/embedder all share); `PhotoLookupImage.tsx`
  positions each box as a percentage of the *displayed* image's natural dimensions, so the two only
  line up if the displayed image was decoded the same way. Immich's own preview/thumbnail pipeline
  (what #206 switched to) decodes and re-orients independently, and real-world Immich bugs exist
  where that disagrees with the source EXIF orientation (immich-app/immich#24807 and similar) --
  when it does, the boxes end up positioned against the wrong orientation/aspect ratio, off-frame
  more often than merely offset. `GET /photo-lookup/{immich_asset_id}/image` now downloads Immich's
  original bytes again (`ImmichClient.download_asset`, restoring the spec's original design) and
  decodes/re-encodes them itself through `open_upright()` + a new `images.to_jpeg_bytes()`, so the
  displayed image is guaranteed to be decoded identically to the one the boxes were computed
  against -- and still always comes back as browser-renderable JPEG regardless of the original's
  format, so #206's HEIC fix isn't lost. `ImmichClient.download_asset_preview()` (added by #206) is
  removed as unused.
- [#210](https://github.com/bradreimer/immich-dog-tagger/issues/210) fixed the Metrics page's
  Progress Over Time chart only ever showing the most recent 10 reclassification passes --
  `MetricsService`'s `history_limit` (`src/immich_dog_tagger/services/metrics.py`) hardcoded that
  cap, so once more than 10 `ClassificationPass` rows existed the chart's window slid forward and
  early history dropped out of the API response entirely (the rows themselves were never pruned
  from `state.db`, only left unqueried). `history_limit` now defaults to 500 -- effectively full
  history for any realistic Reclassify cadence, while still bounding the query. The chart would
  become illegible plotting hundreds of points, so a new `downsampleForDisplay` util
  (`ui/src/features/metrics/utils/downsample.ts`) samples the series down to at most 20 points for
  rendering, always keeping the first and last recorded pass so the line still spans the full
  history; axis scaling and the "Review Queue Reduction ... since pass #N" stat continue to read
  the full, undownsampled series so nothing sampled out shrinks the axis or changes what "first
  pass" means.
- [#194](https://github.com/bradreimer/immich-dog-tagger/issues/194) asset state reconciliation and
  pipeline self-healing, per
  [docs/specs/asset-state-reconciliation.md](../specs/asset-state-reconciliation.md) (FR-1 through
  FR-12). `Scanner.scan()` now diffs a full (unlimited) scan's result set against `state.db` and
  moves any asset Immich no longer returns to a new terminal `AssetStatus.REMOVED`, cleaning up its
  cached original and any crop files not still backing an active-learning embedding example (FR-5);
  `ReviewQueryService.active_review()`/`review_queue_count()`, `GET /crops/{id}`, and
  `SyncService.sync()` all now exclude/skip a removed asset. A resurrected asset (reappears in a
  later scan) resets to `PENDING` rather than staying stranded. Separately, `DetectionService.run()`
  and `ClassificationService.classify()` gained per-asset/per-crop failure isolation mirroring
  `Downloader._download_one()`: a missing cached original or crop file routes the asset back to
  `DOWNLOAD_FAILED` (self-repairing on the next `download`/`detect` pass) instead of aborting the
  whole batch, and a genuine detection/classification error is recorded on that asset
  (`DETECTION_FAILED`/`CLASSIFICATION_FAILED`, now actually assigned for the first time) rather than
  failing the entire job -- resolving the "Detection/classification status ownership needs review"
  Known Issue below. `check-derived-data --repair` turns the existing report-only health check into
  an actual fix for missing downloads/crops (missing embedding sources still need a human, per the
  spec's scope).
- [#218](https://github.com/bradreimer/immich-dog-tagger/issues/218) tightened the review panel's
  desktop two-column layout, per
  [docs/specs/review-panel-space-efficiency.md](../specs/review-panel-space-efficiency.md): the image
  and action columns now stretch to the same row height (`ReviewCard.tsx` grid, `ReviewImage.tsx`)
  instead of top-aligning, so a wide/landscape crop no longer leaves a large empty gap below it next
  to the taller action column; "Wrong species?" and "Not a dog or cat?" (`SpeciesChooser.tsx`,
  `NotAnimalToggle.tsx`) now share one compact card instead of a full card each. Confirmed "View in
  Immich"/"Edit Details" links (`ImmichPhotoLink`, `PhotoLookupLink`) were already present on every
  review item, queue and single-item edit view alike -- no gap there.
- [#221](https://github.com/bradreimer/immich-dog-tagger/issues/221) Photo Lookup can now correct a
  detection's species, not just its identity -- each row's identity `<select>` previously had no
  way to fix a crop assigned the wrong species in the first place (e.g. a cat cropped and
  classified as a dog), since it only ever listed identities of the species already on the crop.
  Reuses Review's existing species-correction write path as-is (`POST
  /classifications/{id}/species`, `ClassificationCorrectionService.correct_species`, #116) rather
  than adding a second one; the shared blue/amber palette moved to
  `ui/src/features/review/utils/speciesStyles.ts` so Review's `SpeciesChooser` and Photo Lookup's
  new compact per-row control read from the same place instead of each defining it. Correcting
  species re-fetches the full lookup afterward (identity/confidence can be reclassified server-side
  under the new species), the same pattern the existing not-animal toggle already uses.
- [#220](https://github.com/bradreimer/immich-dog-tagger/issues/220) stopped Photo Lookup from
  rendering an obviously-wrong overlay box for a `Detection` row that predates the EXIF-orientation
  fixes (#137/#192). That class of stale data was already known and documented (`docs/workflow.md`
  §7: crops/detections written before those fixes stay wrong until an operator manually runs
  `pipeline --force`), but #213/PR #214 made it newly visible -- once Photo Lookup's `/image` route
  started always rendering a correctly-upright image, a stale detection's pre-fix coordinates no
  longer had a similarly-wrong image to (coincidentally) line up with, so the box landed clearly off
  the animal instead. `PhotoLookupImage.tsx` now checks each detection's box against the loaded
  image's actual `naturalWidth`/`naturalHeight` (the same bounds check `crops.py:47` already applies
  at crop-write time, issue #88) and, when it falls outside the frame, shows a "Box not shown ...
  predates an orientation fix and needs reprocessing" banner instead of drawing a mispositioned box.
  Backend/`Detection` rows are untouched -- this is a display-only safeguard, not a fix for the
  underlying stale coordinates, which still needs the `pipeline --force` migration `docs/workflow.md`
  §7 describes (or a lighter-weight per-asset reprocessing path, which #220 leaves open).
- [#225](https://github.com/bradreimer/immich-dog-tagger/issues/225) Library sort by most/least
  recently classified: extends FR-2's two sort axes with a third, reusing `ReviewAction.created_at`
  (already captured, already returned as `LibraryEntry.reviewed_at`) but not previously a sort
  option. New `LibrarySort` enum (`enums.py`) -- a `GET /api/library`-only superset of `ClusterSort`
  plus `reviewed_desc`/`reviewed_asc` -- deliberately kept separate from `ClusterSort` rather than
  extended in place, since "reviewed date" has no meaning for the cluster-approval workspace's
  pending-recommendation pools (`/library/clusters*`, still typed `ClusterSort`); a stray
  `reviewed_desc` there now 422s instead of silently falling through to a confidence sort.
  `ReviewQueryService._order_library()` orders by each classification's most recent `ReviewAction`
  via a correlated `MAX(...)` scalar subquery, same shape as the existing capture-date subquery,
  with never-reviewed photos sorting last under both directions and a classification-id tiebreak --
  the same conventions FR-2.4 already established. See
  [docs/specs/v1.11-library-browse-and-correct.md](../specs/v1.11-library-browse-and-correct.md)'s
  addendum.
- [#230](https://github.com/bradreimer/immich-dog-tagger/issues/230) v1.12.0 Immich Tag Sync: Sync
  previously wrote each classified identity back to Immich as an album only; it now also writes it
  as an Immich **tag** (`/api/tags`), so identity is searchable/filterable directly on the asset in
  Immich, not just implied by album membership. New `TagService`, structurally identical to
  `AlbumService`, and `ImmichClient.list_tags`/`create_tag`/`tag_assets`/`untag_assets`.
  `SyncService` gained an optional `tags: TagService | None` parameter; when provided, `sync()`
  tags new membership and untags stale membership (DT-1113) over the exact same
  `(species, identity) -> asset_ids` map already computed for albums, including manual tags
  (issue #147/#200's `ManualAssetTag`). Both production sync call sites always pass a `TagService`,
  so this is on by default. Deliberately out of scope: writing to Immich's People/face-recognition
  surface -- called out as a bigger, separate decision in
  `docs/competitive-analysis-library-workflow.md` (G8). See
  [docs/specs/immich-tag-sync.md](../specs/immich-tag-sync.md).
- [#234](https://github.com/bradreimer/immich-dog-tagger/issues/234) fixed a production bug: a
  review correction (`POST /classifications/{id}/correct`) autoflushed its `ReviewAction`/
  `CropClassification` writes -- taking state.db's write lock -- and only afterwards called
  `Learner.learn_image()`, which ran OpenCLIP inference to build the reference example while that
  lock was still held. Inference is CPU/GPU-bound and can run long, especially under concurrent
  pipeline load, so a single correction could hold the write lock long enough to exceed the
  `busy_timeout` and surface `sqlite3.OperationalError: database is locked` for every other writer
  in the app, including unrelated actions like creating a new Sync job. `Learner.learn_image()`
  now accepts a precomputed `embedding`, and `ClassificationCorrectionService.correct()` runs the
  embedder before touching the session, so the write lock is only held for the fast writes at the
  end -- matching the embed-before-write ordering `ClassificationService`/`DetectionService`
  already used for their own batch commits (issues #99/#104/#105/#111).
- [#237](https://github.com/bradreimer/immich-dog-tagger/issues/237) fixed a production bug: a
  `sync` job failed with `httpx.ReadTimeout` on `PUT /api/tags/{tag_id}/assets` because
  `ImmichClient` built its `httpx.Client` with no explicit `timeout=`, falling back to httpx's
  5-second default -- too short for a bulk album/tag membership write that scales with the number
  of assets in an identity. Added `Config.immich_timeout_seconds` (env `IMMICH_TIMEOUT_SECONDS`,
  default 60s, following the existing `CROP_PADDING`-style env pattern), threaded through all four
  `ImmichClient(...)` construction sites.
- [#241](https://github.com/bradreimer/immich-dog-tagger/issues/241) Library filters, sort, and
  page persist in the URL, so a refresh returns to the same view instead of resetting to
  defaults. `LibraryPage` now reads `species`/`identity`/`reviewed`/`capturedAfter`/
  `capturedBefore`/`sort`/`offset` from `window.location.search` on mount and writes them back
  via `history.replaceState` on change (new `libraryUrlState.ts`), omitting params at their
  default value to keep the URL minimal. `replaceState` rather than `pushState` deliberately
  avoids filling browser history with every filter tweak. The existing "filter changed -> reset
  pagination/selection" effects, and the "species changed -> clear a now-invalid pet selection"
  effect, previously ran (harmlessly, as no-ops) on mount too; they're now guarded so an offset
  or identity restored from the URL isn't immediately clobbered before the first load. There is
  only one Library tab/route (`/library`) -- "Photo Library" is spec-title language, not a
  second tab. See [docs/specs/library-url-filter-persistence.md](../specs/library-url-filter-persistence.md).
- [#243](https://github.com/bradreimer/immich-dog-tagger/issues/243) fixed a follow-up to #237: a
  `sync` job still failed with `httpx.ReadTimeout` on `PUT /api/tags/{tag_id}/assets` for an
  identity with enough assets that a single bulk request outran even #237's generous 60-second
  timeout -- and, worse, that one identity's failure aborted every other identity's album/tag sync
  in the same job. `ImmichClient.add_assets_to_album`/`remove_assets_from_album`/`tag_assets`/
  `untag_assets` now split `asset_ids` into fixed-size batches (`ASSET_BATCH_SIZE = 200`) rather
  than sending the whole list in one request. `SyncService.sync()` now catches a per-identity
  album/tag write failure (add or stale-removal) instead of letting it propagate, logs it, and
  continues syncing the remaining identities; a failed identity's previous `SyncedAsset` tracking
  is left untouched (rather than overwritten with a "current" state that was never actually
  confirmed) so the next sync retries it. `SyncSummary` gained a `failed_identities` list, surfaced
  in the sync job's progress message and the CLI's `sync` output, so a partial failure stays
  visible rather than only appearing in the server logs.
- [#246](https://github.com/bradreimer/immich-dog-tagger/issues/246) auto-detect and batch-repair
  stale (EXIF-orientation) detections from Overview. `Asset` gained cached `exif_width`/
  `exif_height`/`exif_orientation` from the same Immich `exifInfo` response already used for
  latitude/longitude; `StaleDetectionService.check()` flags photos whose stored `Detection` box
  geometrically cannot fit a 90/270-degree-rotated asset's upright bounds while still fitting its
  raw dimensions -- an unambiguous signal needing no re-download or re-detection (only that
  rotation subset is detectable this way; 180-degree/mirrored cases are out of reach, per the
  spec's Non-goals). Overview shows a new "Stale Detections" health tile and, when unhealthy, a
  batch-repair action (`POST /diagnostics/stale-detections/repair`) that reuses the existing
  per-photo `AssetRepairService.repair()` (#226) across every flagged asset. Reviewed photos are
  excluded by default -- repairing one discards its review history -- and including them requires
  an explicit opt-in switch, never a hidden default. See
  [docs/specs/stale-detection-auto-repair.md](../specs/stale-detection-auto-repair.md).
- [#253](https://github.com/bradreimer/immich-dog-tagger/issues/253) reverted #245/#250's "Classify"
  action: clicking it on a real Photo Lookup instance did nothing observable (no error, row never
  turned into a correctable one), leaving a dead-end control that looked functional but wasn't.
  Photo Lookup's `classification_id === null` rows are back to the pre-#245 plain "Not classified
  yet" text, with no on-demand classify-pending endpoint. A proper fix -- letting a human assign an
  identity (or mark not-a-dog/cat) directly on such a row, and explicitly map a crop-less detection
  to a dog/cat as a manual override -- is tracked separately; root cause of the non-functional
  button was not confirmed before reverting.
- [#251](https://github.com/bradreimer/immich-dog-tagger/issues/251) Photo Lookup: hovering a row
  in the detection list highlights that detection's box on the photo above it (raised `z-index` and
  a highlight ring), so overlapping boxes stay tellable apart from their numbered row.
  `PhotoLookupPage` lifts a `hoveredDetectionId` state; `DetectionList` reports hover in/out per row
  by `detection_id`. See [docs/specs/photo-lookup.md](../specs/photo-lookup.md)'s "highlight hovered
  detection's box" addendum.
- [#257](https://github.com/bradreimer/immich-dog-tagger/issues/257) fixed a false-failure report
  from the #246 stale-detection batch repair: the `/api/` proxy location in `ui/nginx.conf` had no
  `proxy_read_timeout`/`proxy_send_timeout` set, so nginx's 60s default would 504 the client on a
  large batch (repair runs synchronously, one asset at a time) while the backend kept working to a
  successful completion in the background. Both timeouts are now 600s.
- [#259](https://github.com/bradreimer/immich-dog-tagger/issues/259) fixed a production bug: Sync
  reported success and updated albums correctly, but the Immich tags it created (#230) stayed
  empty -- no photos ever ended up associated with them. Immich's bulk album/tag membership
  endpoints (`PUT /api/albums/{id}/assets`, `PUT`/`DELETE /api/tags/{id}/assets`) return HTTP 200
  with a per-asset `[{id, success, error}]` body even when every asset is rejected (e.g.
  `no_permission`, since Immich tags are per-owner and not shareable the way albums are), and
  `ImmichClient` only checked `response.raise_for_status()`, ignoring that body entirely.
  `add_assets_to_album`/`remove_assets_from_album`/`tag_assets`/`untag_assets` now inspect the
  response for per-item failures (a `duplicate` result is not a failure) and raise their existing
  client error when found, so the identity is caught by `SyncService`'s existing per-identity
  failure handling (#243) -- surfaced in `SyncSummary.failed_identities` and retried on the next
  sync -- instead of being silently recorded as synced. A permission-denied (`no_permission`)
  failure specifically is now distinguished from other failures end to end: the four
  `ImmichBulkWriteError` subclasses expose a `permission_denied` property from the failed items
  they carry, `SyncIdentitySummary` gained a `permission_error` flag set from it, and both the
  sync job's progress message and the CLI's `sync` output append a pointer to the exact Immich
  API key permissions Sync needs -- new [docs/immich-api-key-permissions.md](../immich-api-key-permissions.md),
  linked by its `github.com/.../blob/main/...` URL rather than "see logs for details" -- instead
  of leaving the operator to guess why photos aren't showing up.
- [#265](https://github.com/bradreimer/immich-dog-tagger/issues/265) v1.13.0 Feature PR Minor
  Version Bump: `scripts/bump_minor_version.sh` bumps `pyproject.toml`'s minor version
  (`X.Y.Z` -> `X.(Y+1).0`) and reruns `uv lock`; a new `feature-version-bump-check` CI job reads
  the issue numbers a PR body closes and, if any is labeled `user-story`, fails unless
  `pyproject.toml`'s minor version increased relative to the PR's base commit. Bug fixes and PRs
  closing no issue are unaffected. `CONTRIBUTING.md`/`docs/development-workflow.md` document the
  convention. This release is itself the first PR the check applies to. See
  [docs/specs/feature-pr-version-bump.md](../specs/feature-pr-version-bump.md).
- [#267](https://github.com/bradreimer/immich-dog-tagger/issues/267) Photo Lookup: a crop-less
  detection (raw YOLO label outside `{dog, cat}` -- by construction, per #261, never actually a dog
  or cat) now renders pre-settled as "Not a dog or cat", the same as an explicitly-marked row,
  instead of an inline species-picker/"Map to Dog or Cat"/separate confirm button asking the owner
  to decide something the detector already told them. Both rows' escape hatch is relabeled
  "Reclassify" (was "Undo" on the explicit-mark row only) and, for a crop-less row, always maps to
  species Dog with identity Unknown via the existing `assignDetection` (#261) endpoint, ready for the
  ordinary species-toggle/identity `<select>` controls to adjust from there. The crop-less row's
  separate "confirm not a dog or cat" action (`markDetectionNotAnimal`/`POST .../not-animal`) is no
  longer wired to a Photo Lookup button -- its backend endpoint and service are left in place,
  independently tested, just unreachable from this page now. See
  [docs/specs/photo-lookup.md](../specs/photo-lookup.md)'s corresponding addendum and
  [ADR-009](../adr/ADR-009-manual-reclassification-contract.md)'s update.

- [#269](https://github.com/bradreimer/immich-dog-tagger/issues/269) Insights refinement: resolved
  v1.7.0's deferred "one home or two" question by removing the duplicate favourite-place/
  favourite-human stat tiles (`InsightsSummary.top_place`/`top_person`) now that the same two facts
  render as cards via `FavouritePlaceProvider`/`FavouriteHumanProvider`. Added four new
  `InsightProvider`s: `MostActiveMonthProvider`, `LongestStreakProvider`, `YearOverYearProvider`,
  and `BestFriendProvider` -- the first real use of the `InsightScope.LIBRARY` escape hatch
  ADR-005 reserved for v1.6.0's deferred "Best Friends" pet-to-pet co-occurrence item. Also fixed
  `InsightsService.top_photos()`, which previously ranked by raw confidence with no source filter:
  since `ClassificationCorrectionService.correct()` always writes `confidence = 1.0` for a human
  decision (`REVIEW`/`MANUAL`), "Top photos" was really just "photos a human tagged" rather than
  the classifier's own best guesses. Now filters to `ClassificationSources.AUTO` before ranking, and
  the UI's empty state distinguishes "no auto-classified photos yet" from "no confirmed photos yet."
  See [docs/specs/insights-refinement.md](../specs/insights-refinement.md).

- [#271](https://github.com/bradreimer/immich-dog-tagger/issues/271) "Dogs Over Time" / "Cats Over
  Time" seasonal stacked-area charts on the Metrics tab, below "Progress Over Time" -- confirmed
  photo volume per season, stacked by individual pet identity (top 4 by total volume + an "Other"
  band, sized to this app's 5-color validated categorical palette). Sourced from
  `PetOccurrence`/`Asset.captured_at` (the same "when was this photo taken" concept the Insights
  page's time-based facts already use), keyed via a new `MetricsService.species_timeline()` and
  `GET /metrics/species-timeline/{species}` -- a dedicated endpoint so the always-loaded `GET
  /metrics` payload doesn't grow. Seasons are Northern-Hemisphere meteorological quarters, labeled
  `"{Season} {Year}"`; Winter is labeled by the December that starts it (Dec Y + Jan/Feb (Y+1) both
  bucket into `"Winter Y"`), and gap seasons between an identity's first and last confirmed photo
  are zero-filled rather than skipped. `_species_breakdown()`, `_detection_coverage()`, and
  `ProgressOverTimeChart`'s existing per-pass X axis are unchanged. See
  [docs/specs/species-volume-over-time-charts.md](../specs/species-volume-over-time-charts.md).

- [#273](https://github.com/bradreimer/immich-dog-tagger/issues/273) "Dogs Over Time" / "Cats Over
  Time" chart refinements, frontend-only, following up on #271's explicitly-deferred filtering
  polish: X-axis season labels rotate vertically instead of overlapping; `SpeciesTimelineChart` no
  longer downsamples to 20 points, so every season the backend returns actually renders; the
  stacked-area boundaries are now a smoothed Catmull-Rom-to-Bezier curve that still passes exactly
  through each plotted season's true value; each legend entry is clickable to isolate that
  identity (rescaling the Y axis and tooltip to it alone, click again to restore the full stack);
  and the chart now measures its container via `ResizeObserver` and renders at that width instead
  of a fixed 760px SVG, filling the card. No backend/API change. See
  [docs/specs/species-timeline-chart-refinements.md](../specs/species-timeline-chart-refinements.md).

- [#275](https://github.com/bradreimer/immich-dog-tagger/issues/275) "Dogs Over Time" / "Cats Over
  Time" grouped by calendar year instead of season, superseding #271's season grain (`_season_bucket`
  and its helpers are removed -- a plain `captured_at.year` bucket key replaces them, no more
  Winter-crosses-a-year-boundary special case). X-axis labels are back to horizontal (`"2025"`
  instead of `"Winter 2025"`), reverting #273's vertical rotation now that there's one point per
  year instead of four. Also raised `TOP_N_TIMELINE_IDENTITIES` from 4 to 6 and extended the
  categorical chart palette with two more dataviz-skill-validated colors (`--chart-6` magenta,
  `--chart-7` green), reordered as blue/aqua/violet/yellow/magenta/green/red -- validated with
  `scripts/validate_palette.js` in both light and dark mode (`--chart-1..5` themselves are
  unchanged, since `ProgressOverTimeChart` also depends on `--chart-3`). See
  [docs/specs/species-timeline-yearly-grouping.md](../specs/species-timeline-yearly-grouping.md).

- [#279](https://github.com/bradreimer/immich-dog-tagger/issues/279) fixed `GET
  /dogs/{id}/insights/top-photos` 500ing for identities with a `PetOccurrence` orphaned by a
  deleted `CropClassification` (32% of one live library's identities were affected). Root cause:
  `PetOccurrence.classification` was a plain `relationship()` with no `back_populates`/cascade
  from `CropClassification`, so deleting a `CropClassification` (most commonly Repair's
  `session.delete(detection)` cascade, #226) had no way to also remove the `PetOccurrence` row
  referencing it. `CropClassification` now has a `pet_occurrence` relationship with
  `cascade="all, delete-orphan"`, so the ORM cleans this up automatically on every current and
  future deletion path. A startup migration in `database.py` (`_cleanup_dangling_pet_occurrences`)
  deletes any already-dangling rows on existing databases, and `InsightsService.top_photos()`
  defensively skips an occurrence whose `classification` fails to resolve, so a database from
  before this fix can't 500 the endpoint even before its next startup migration runs.

- [#277](https://github.com/bradreimer/immich-dog-tagger/issues/277) fixed a production bug: a
  recurrence of #164's `GET /crops/{id}` connection-pool exhaustion at the larger (40-connection)
  pool #164 introduced. Root cause confirmed as a third mechanism beyond #164's own burst-size/
  lazy-loading story: FastAPI only runs a `Depends(yield)` dependency's cleanup *after* the full
  response has been sent, so the session used to look up a crop's file path stayed checked out of
  the pool for as long as the image took to stream back to the client, not just for the quick
  lookup itself -- turning network-bound transfer time into pool pressure regardless of burst size.
  `GET /crops/{id}` (`crops.py`'s `crop` route, via `false_positives.py`'s new
  `get_viewable_crop_path()`) and `GET /embedding-examples/{id}/image` (same pattern,
  `embedding_examples.py`) now open and close their own short-lived session synchronously inside
  the endpoint, returning a plain path before `FileResponse` starts streaming, so each connection
  is held only for the millisecond-scale query rather than the whole transfer. `POST`/`DELETE
  /crops/{id}/not-animal` are unaffected (small JSON responses, still via `FalsePositiveService`/
  `Depends(get_session)`). Regression tests in `tests/api/test_crops.py` and
  `tests/test_embedding_examples.py` pin the fix directly (DB connection checked back in before the
  first response byte is sent, verified to fail against the prior code) rather than relying on
  burst-timing races that an in-process `TestClient` can't reliably reproduce.

- [#285](https://github.com/bradreimer/immich-dog-tagger/issues/285) reversed #269's Top Photos
  filter: the section is now "the clearest photos of this pet," not a classifier-confidence
  leaderboard, so every `ClassificationSources` value (`AUTO`, `REVIEW`, `MANUAL`) is eligible
  again. Ranking moved off identity-classification confidence (always 1.0 for a human decision,
  which is exactly the problem #269 fixed) onto `Detection.confidence` -- YOLO's own confidence
  that the bounding box is a clean, well-formed animal, which is orthogonal to identity matching
  and untouched by review/correction. `InsightsService.top_photos()`'s `TopPhoto.confidence` field
  is renamed `clarity` to reflect the new meaning, same rename in `TopPhotoResponse`. UI drops the
  per-thumbnail confidence percentage (no longer identity confidence, and a raw detection score
  isn't itself meaningful to an owner) for the photo's captured date, and simplifies the section's
  empty-state copy since "every photo was manually tagged" is no longer a real reason for it to be
  empty. See [docs/specs/top-photos-by-clarity.md](../specs/top-photos-by-clarity.md).

- [#315](https://github.com/bradreimer/immich-dog-tagger/issues/315) added a "Continue browsing in
  Library" link at the bottom-right of the Insights Top photos panel, so a pet's highest-clarity
  photos aren't a dead end -- it opens the Library tab pre-filtered to that same species/pet via
  the query params `libraryUrlState.ts` already parses (`?species=&identity=`), the same bridge
  pattern issue #289 established in the other direction (Library -> Review). Only rendered when at
  least one top photo exists. `InsightsSummary`/`GET /dogs/{id}/insights/summary` gained
  `identity_species`, needed to build the species-scoped link since the Insights page didn't
  previously know a pet's species.

- [#323](https://github.com/bradreimer/immich-dog-tagger/issues/323) exposed
  `DerivedDataService.repair()`'s existing missing-crops/missing-downloads fix as a one-click
  Overview action, mirroring the Stale Detections tile's check-then-batch-repair pattern (see
  [docs/specs/broken-crop-auto-repair.md](../specs/broken-crop-auto-repair.md)). New
  `POST /diagnostics/derived-data/repair` endpoint; `GET /diagnostics`'s `derived_data` section
  gains `reviewed_at_risk` (how many of the missing-crop-affected assets have recorded review
  history that repairing would discard); the Derived Data tile gets a "Repair" action with a
  confirmation step stating that count, matching `StaleDetectionRepairAction`'s pattern. Also
  fixed `DerivedDataService.repair()` itself to commit (or roll back) each asset individually
  instead of one final commit at the end, so one asset's failure can't abort the rest of the
  batch or leave an earlier asset's already-repaired state uncommitted.

- [#326](https://github.com/bradreimer/immich-dog-tagger/issues/326) extended the per-photo Repair
  action (`AssetRepairService.repair()`, issue #226) to also refresh the asset's Immich-cached
  timestamp/location/other metadata (`captured_at`, latitude/longitude/country/state/city,
  `is_favorite`, `people`, `exif_*`), fetched via a new `ImmichClient.get_asset()` single-asset
  call rather than paging the whole library. Refreshed and committed before the destructive
  download/detect/classify steps, so a later pipeline failure doesn't discard it, and a metadata-
  fetch failure short-circuits Repair with a clear message instead of proceeding. Location is now
  also surfaced on Photo Lookup (`PhotoLookupService`/`PhotoLookupResponse` gain latitude/
  longitude/country/state/city) next to the existing "Taken {date}" line, which already reflected
  the timestamp refresh via the page's existing post-repair re-fetch. See
  [docs/specs/photo-lookup.md](../specs/photo-lookup.md)'s new addendum.

- [#333](https://github.com/bradreimer/immich-dog-tagger/issues/333) Review tab Grouped mode: a
  new **Grouped** / **Queue** toggle on `/review`, reusing the v1.8 clustering/bulk-approval
  backend (`RecommendationClusterService`, `ClusterApprovalService`) ADR-008 left in place but
  unreachable from any UI. New `ReviewGroupingService` (`services/review_groups.py`) clusters the
  *entire active review queue* -- every identity with at least one pending item, not one pet
  selected up front -- by running the existing per-identity clustering for each and merging the
  results, largest group first; a cluster of exactly one photo is excluded, since it has no
  batching benefit over Queue mode. New read-only `GET /review/groups`. Approving or rejecting a
  group reuses `/library/clusters/approve` and `/library/clusters/reject` unchanged -- same
  provenance, same accounting. Also ships the escape hatch a mixed grouping needs: "Multiple dogs/
  cats here? Review individually" drops a group's members into a mini one-at-a-time queue reusing
  `ReviewCard`/`useReviewKeyboard` exactly as Queue mode does, so a grouping that turns out to
  span more than one animal never forces a bad bulk approval or an all-or-nothing reject. Queue
  mode is unchanged and stays the default. See
  [docs/specs/review-tab-batch-approval.md](../specs/review-tab-batch-approval.md).

- [#334](https://github.com/bradreimer/immich-dog-tagger/issues/334) fixed a real-world
  performance bug in #333's Grouped mode: `ReviewGroupingService.groups()` clustered every
  identity with pending work by calling `RecommendationClusterService.clusters()` once per
  identity, and each call re-ran `_candidate_ids()`'s own full-species scan of the pending pool --
  on a library with a few thousand pending candidates across a dozen-plus identities, loading or
  refreshing Grouped mode took 30+ seconds. New `RecommendationClusterService.pending_pool()`/
  `clusters_in_pool()` let `groups()` fetch each species' candidate pool once and slice it per
  identity, instead of every identity re-scanning it; `clusters()` itself (the single-identity
  Library cluster view, which interleaves reads with writes on the same service instance) is
  untouched and still re-queries fresh every call.

- [#335](https://github.com/bradreimer/immich-dog-tagger/issues/335) added FR-10 to the same spec:
  a group card now offers "Approve N as `<candidate>`" for each of the representative photo's
  other top-predicted identities (not just the one the group is clustered under), writing through
  the existing `reassignCluster`/`POST /library/clusters/reassign` path #166 built for the Library
  view, so a visually-correct group proposed under the wrong dog settles in one click instead of a
  fallback to one-at-a-time review.

- [#337](https://github.com/bradreimer/immich-dog-tagger/issues/337) refined Grouped mode's
  default selection with the temporal/spatial signal Queue mode already had but Grouped mode
  ignored: `ReviewGroupingService.groups()` now flags any cluster member whose own top-ranked
  prediction (`candidates[0]`, already sorted by `weighted_score = similarity * temporal_weight *
  spatial_weight`, ADR-003/ADR-007) isn't the group's identity -- it was pooled in by raw visual
  similarity alone, not because the group's identity is actually its best-supported match.
  `ReviewGroupCard` starts a flagged member deselected and labels it with the same
  `temporal-mismatch`/`location-mismatch` vocabulary Queue mode's `ReviewReason` already shows
  (plus a new `different-top-prediction` case when neither weight alone explains it), so a bulk
  "Approve N as `<identity>`" can't silently misassign a look-alike's photo. No new write path and
  no change to the clustering algorithm itself -- purely a refinement of each cluster's default
  selection. `TEMPORAL_MISMATCH_THRESHOLD`/`SPATIAL_MISMATCH_THRESHOLD` (formerly private to
  `review_query.py`) are now shared with `review_groups.py` so both modes agree on what counts as
  a mismatch. See
  [docs/specs/review-groups-temporal-spatial-refinement.md](../specs/review-groups-temporal-spatial-refinement.md).

- [#208](https://github.com/bradreimer/immich-dog-tagger/issues/208) consolidated the review
  panel beside the image and added a review-milestone celebration, per
  [docs/specs/review-tab-engagement-and-layout.md](../specs/review-tab-engagement-and-layout.md):
  `ReviewCard.tsx` moved to a two-column grid at the `lg` breakpoint (image left, a consolidated
  prediction/species/identity/not-animal panel right) so the most-used controls are reachable
  without scrolling; "Similar memory" (`SimilarExample.tsx`) became collapsed by default with its
  reference image mounted only once expanded, so flipping through a queue no longer fetches an
  image nobody looked at; and a small, non-blocking, `aria-live="polite"`,
  `prefers-reduced-motion`-respecting celebration (`ReviewMilestoneCelebration.tsx`) fires when the
  lifetime `reviewed` count crosses a multiple of 10, in the queue view only. Shipped and merged
  in the same change that added the spec, but never recorded here or in the roadmap at the time --
  documented retroactively during a docs/specs cleanup pass that found it undocumented.

- [#339](https://github.com/bradreimer/immich-dog-tagger/issues/339) shipped default detection
  checkpoint changed from `yolo11n.pt` (nano) to `yolo11m.pt` (medium) -- `config.py`'s
  `YOLO_MODEL` fallback, `docker-compose.yml`, and `.env.example` -- for better dog detection
  accuracy at a still-reasonable CPU/GPU cost for a self-hosted single-container deployment.
  `YOLO_MODEL` remains fully operator-overridable; `ultralytics.YOLO(...)` auto-downloads the new
  checkpoint on first use the same way it did for nano, so no provisioning step changed. No change
  to the identity-classification (OpenCLIP) stage.

- [#341](https://github.com/bradreimer/immich-dog-tagger/issues/341) fixed a real bug in Grouped
  mode (#333): its pending pool (`RecommendationClusterService.pending_pool()`,
  `ReviewGroupingService._pending_identity_species_pairs()`) only checked "no `ReviewAction` yet",
  never the confidence-vs-threshold condition Queue mode's `active_review()`/`review_queue_count()`
  already apply -- so a photo the classifier was already confident about, but that had never been
  individually approved, was pooled and clustered right alongside items that actually needed a
  human decision, and kept resurfacing group after group since nothing ever wrote a `ReviewAction`
  for it. Same class of bug as DT-1115, in the Grouped-mode pooling path instead of the stats path.
  Both queries now apply the same `identity IS NULL OR confidence < threshold` condition
  `active_review()` uses, with the effective `ClassifierPolicy` (tagging-sensitivity-aware, from
  `AppSettingsService.policy()`) threaded through `RecommendationClusterService`/
  `ReviewGroupingService` the same way `get_review_query_service` already threads it. `/library/
  clusters`'s per-pet view (`clusters()`/`_candidate_ids()`) is intentionally unchanged -- that is
  a different, broader "everything pending for this pet" audit, not the review queue.

- [#348](https://github.com/bradreimer/immich-dog-tagger/issues/348)
  ([docs/specs/json-config-file.md](../specs/json-config-file.md)) added a JSON configuration file as
  a new, opt-in source for Immich configuration, mounted into the container the same way
  `state`/`cache`/`models` already are (`config.example.json`, `CONFIG_FILE` env var,
  `HOST_CONFIG_FILE` in `.env`/`docker-compose.yml`). `load_config()` now exposes
  `Config.accounts` (a tuple of `ImmichAccount(name, api_key)`), giving
  [#346](https://github.com/bradreimer/immich-dog-tagger/issues/346) somewhere to declare more
  than one Immich account; `Config.immich_api_key` is unchanged and reads the first account's key,
  so every existing caller keeps working untouched. No `CONFIG_FILE`/no mounted file falls back
  to the legacy `IMMICH_URL`/`IMMICH_API_KEY`/`IMMICH_EXTERNAL_URL`/`IMMICH_TIMEOUT_SECONDS`
  environment variables with no error -- including when Docker auto-creates a directory at the
  mount point because the host file doesn't exist yet, which is treated the same as "no file". A
  present-but-invalid file (malformed JSON, missing `immich.url`, zero accounts, or a duplicate
  account name) raises `ConfigError` naming the file and the problem, caught at both process entry
  points (CLI `main()`, the API's startup `lifespan()`) as a clean one-line error instead of a
  stack trace. Both sources present at once: the file wins and a startup log line names the
  ignored environment variables.

- [#353](https://github.com/bradreimer/immich-dog-tagger/issues/353) fixed a Photo Lookup bug
  violating ADR-009's manual-reclassification contract: `DetectionList.tsx`'s `DetectionRow`
  rendered a read-only species badge and "Not classified yet" -- no species buttons, no identity
  selector, only the not-animal toggle -- for any detection with `crop_id !== null` but
  `classification_id === null` (a crop that exists but was never classified, e.g. after Repair
  re-detects a photo and the classify pass doesn't produce a `CropClassification` for every crop).
  New `ManualDetectionAssignmentService.assign_crop()` (shares its embed/`correct()` logic with the
  existing crop-less `assign()` via a new `_classify_new_crop()` helper) gives such a crop its
  first species/identity decision without re-downloading or re-cropping from Immich, since the
  crop image already exists; wired up as `POST /crops/{crop_id}/assign` and the frontend's
  `assignCrop()`. `DetectionRow` now shows working Dog/Cat buttons for this state, which create the
  missing classification via `onAssignCrop` instead of `onCorrectSpecies` (which has nothing to
  correct yet) -- the identity selector and normal per-classification controls appear on the next
  render once assignment creates the classification.

- [#356](https://github.com/bradreimer/immich-dog-tagger/issues/356) investigated a report that
  correcting a Review item's species from Cat to Dog failed with an error in both Queue and
  Grouped-split-view. `ClassificationCorrectionService.correct_species()` itself was not
  direction-specific or otherwise broken (confirmed with new regression tests exercising Cat->Dog
  with an existing identity, a real `Learner.forget_image()` call, and rescoring -- a gap the
  existing tests had left uncovered, having only ever exercised Dog->Cat); the actual failure was
  a `404` from `session.get(CropClassification, classification_id)`, meaning the classification a
  reviewer's already-loaded page held in memory had been deleted server-side (e.g. a Repair or the
  Overview "repair missing crops" derived-data action reprocessing the same photo elsewhere) --
  `review_query.py`'s own note that the queue fetches once and works through it locally means
  nothing in Queue mode, Grouped split view, or the single-item edit page ever detected or
  recovered from that. `correctClassification()`/`correctSpecies()`/`skipClassification()` now
  throw the existing `ClassificationNotFoundError` on a 404 (previously only `getClassification()`
  did), and `markCropNotAnimal()`/`unmarkCropNotAnimal()` throw a new `CropNotFoundError`; all
  three Review surfaces now drop the stale item (or, for the single-item page, show its existing
  "not found" screen) with a message explaining why, instead of a misleading "Failed to correct
  species".

- [#358](https://github.com/bradreimer/immich-dog-tagger/issues/358) fixed the same #356 race for
  Photo Lookup, which #356 had explicitly left out of scope: correcting a detection's species (and,
  by the same gap, its identity or not-animal flag) failed with a raw "Classification X not found"
  error and never recovered, so retrying against the same now-stale id 404'd repeatedly.
  `PhotoLookupPage.tsx` already called the same `correctClassification()`/`correctSpecies()`/
  `markCropNotAnimal()`/`unmarkCropNotAnimal()` functions #356 taught to throw
  `ClassificationNotFoundError`/`CropNotFoundError` on a 404, but never caught them -- the error
  just reached `DetectionList.tsx`'s per-row handler, which only showed the raw message. All three
  handlers now catch these and re-fetch the photo's current data (fresh ids) with an explanatory
  message, the same recovery Review already has, instead of leaving a permanently-failing id on
  screen.
- [#360](https://github.com/bradreimer/immich-dog-tagger/issues/360) fixed a labeling
  inconsistency in the manual-reclassification contract ([ADR-009](../adr/ADR-009-manual-reclassification-contract.md)):
  Review/Library's "not a dog or cat" undo control (`NotAnimalToggle.tsx`) still read "Undo — this
  is a dog or cat" while Photo Lookup's equivalent control was renamed "Reclassify" by issue #267,
  since both always lead to the same place (species Dog, identity Unknown, ready for further
  correction). `NotAnimalToggle.tsx` now reads "Reclassify" too, matching every other manual-
  reclassification surface; ADR-009 gained a consequence entry making explicit that a wording
  drift like this one is itself a violation of the contract, not a separate cosmetic issue.
- [#362](https://github.com/bradreimer/immich-dog-tagger/issues/362) fixed a crash on installs that
  upgraded to the MegaDescriptor embedder ([ADR-010](../adr/ADR-010-dog-reid-embedding-model.md))
  but hadn't run Re-embed yet. Stored 512-dim OpenCLIP vectors and new 1536-dim vectors were
  compared directly, so every Reclassify failed with "shapes (512,) and (1536,) not aligned", and
  `POST /classifications/{id}/species` returned 404 because the route mapped that `ValueError` to
  "not found". `IdentityClassifier.classify()` now takes the query's `embedding_model` and only
  compares examples stamped with the same model; every caller passes it. Reclassify logs a
  warning naming how many stored vectors are stale and pointing at Re-embed. The classifications
  routes now return 404 only for a new `ClassificationNotFoundError`, so other failures surface
  as server errors instead of "not found".
- [#368](https://github.com/bradreimer/immich-dog-tagger/issues/368) fixed the same mixed-model
  crash in Grouped Review: `GET /review/groups` returned 500 ("array at index 0 has size 1536 and
  the array at index 55 has size 512") because `RecommendationClusterService._build_clusters()`
  stacked every pending crop's vector into one matrix. It now clusters each embedding model's
  vectors separately (keyed by model and dimension), so crops still on the previous model stay
  reviewable in their own groups until Re-embed runs, and no cluster ever mixes models.

- [#366](https://github.com/bradreimer/immich-dog-tagger/issues/366) v1.35.0 Grouped review focus
  mode ([spec](../specs/review-grouped-focus-mode.md)): Grouped mode now shows one group at a time
  ("Group X of N", Previous/Next, arrow keys) instead of a stacked list. Member thumbnails grew
  from 64px to a responsive grid of at least 160px squares. The action panel reuses Queue mode's
  `IdentityChooser`, `SpeciesChooser`, and `NotAnimalToggle`, applied to the selected members:
  the starred identity approves (`approveCluster`), any other same-species identity reassigns
  (`reassignCluster`, replacing #335's runner-up buttons), and Skip / wrong species / not a dog or
  cat call the existing per-photo endpoints, skipping and reporting stale members (#356).
  "Not `<identity>`" and "Review individually" stay. Keys `1`-`9` and `S` act on the selection.
  UI-only; no API changes.
- [#373](https://github.com/bradreimer/immich-dog-tagger/issues/373) v1.37.0 `reembed` and
  `reclassify` CLI commands. Both run the existing REEMBED/RECLASSIFY jobs through the shared job
  runner, as `detect` and `classify` do, so they are recorded in job history, and they exit with
  status 1 when the job fails. `reembed` also runs the Reclassify pass that the REEMBED job
  already includes. This gives a shell recovery path for
  [#371](https://github.com/bradreimer/immich-dog-tagger/issues/371): `immich-dog-tagger reembed`.
- [#375](https://github.com/bradreimer/immich-dog-tagger/issues/375) v1.37.1 Grouped Review no
  longer shows photos deleted in Immich. Queue mode already excluded `REMOVED` photos, but the
  Grouped Review pools didn't, so those photos' images returned 404. All review surfaces now share
  one `classification_asset_removed()` condition.
- [#410](https://github.com/bradreimer/immich-dog-tagger/issues/410) v1.50.0 Automatic Reclassify
  (queued after corrections, undo, and cluster approve/move/reassign) waits 30 minutes after the
  last completed or canceled Reclassify. A request inside the cooldown is dropped, not deferred:
  the first request after it queues one pass covering every correction since. Manual and scheduled
  runs ignore the cooldown, and a failed pass doesn't start one. A running Reclassify can now be
  canceled from the Jobs page; it stops between chunks, keeps the chunks already committed, and is
  recorded as a `canceled` pass. Spec:
  [review-instant-advance-and-undo](../specs/review-instant-advance-and-undo.md).
- [#405](https://github.com/bradreimer/immich-dog-tagger/issues/405) v1.49.0 Sync tags every
  identified pet in Immich but only creates an album for pets with at least `ALBUM_MIN_PHOTOS`
  photos (default 50; `0` = album for everyone). Existing albums are never deleted when a pet falls
  below the threshold. Spec: [album-minimum-photos](../specs/album-minimum-photos.md).
- [#403](https://github.com/bradreimer/immich-dog-tagger/issues/403) v1.48.0 Grouped Review shows a
  "View in Immich" link under each member thumbnail and the group's earliest-latest capture dates
  in its header, matching Queue mode. UI-only; the API already returned both.
- [#377](https://github.com/bradreimer/immich-dog-tagger/issues/377) v1.38.0 OpenCLIP is the
  embedding model again ([ADR-011](../adr/ADR-011-restore-openclip-embedding-model.md)). After
  Re-embed under MegaDescriptor, a real library's confidently classified crops fell from about
  10,400 to 586. A leave-one-out check on 4,693 reviewed examples found 49.4% top-1 accuracy when
  the match had to come from a different day, so no threshold could recover it.
  `OpenClipEmbedder` reuses the legacy `openclip:` model stamp, so never-re-embedded vectors stay
  comparable. Owners who ran Re-embed under MegaDescriptor run `reembed` once after upgrading.
- [#382](https://github.com/bradreimer/immich-dog-tagger/issues/382) v1.39.0 Review advances
  instantly and `Z` undoes the last identity choice
  ([spec](../specs/review-instant-advance-and-undo.md)). Choosing an identity in Queue mode used to
  wait about 10 seconds for `POST /classifications/{id}/correct`, which runs embedding inference
  on the crop, before showing the next photo. The queue now moves on at once and saves in the
  background; a failed save puts the photo back with an error. `Z` (or the Undo button) reverses
  the newest choice through the new `POST /classifications/{id}/undo-review`, which deletes that
  `CORRECT` review action, forgets the crop's learned example, and rescores the stored embedding
  (`ClassificationCorrectionService.undo_correction()`). Species correction, Skip, and Not a dog
  or cat still wait and behave as before. The next crop image is also preloaded.
- [#401](https://github.com/bradreimer/immich-dog-tagger/issues/401) v1.47.0 Most Common Pairs
  cards now open the Library scoped to photos containing both pets
  ([spec](../specs/friends-in-frame.md)). `GET /library` treats a repeated `identity` param as an AND
  query (backed by `PetOccurrence`, so it matches the pair's count); the Library restores it from
  the URL, shows a removable "Photos also with" chip, and hides "Review these" while it is active.
  Backend tests were written but could not be run in the authoring environment (no final Python
  3.14); UI build/lint/tests pass. Not yet checked in a browser.
- [#396](https://github.com/bradreimer/immich-dog-tagger/issues/396) v1.46.0 Most Common Pairs and
  the Friends in Frame Metrics section ([spec](../specs/friends-in-frame.md)). A "Friends in Frame"
  card now sits before "Dogs Over Time" on the Metrics tab: the network, then Most Common Pairs, a
  horizontally scrolling row of thumbnail-pair cards ranked by shared photos (top 6, "Show more"
  up to 24). Hovering a card lights its edge in the network. The section hides itself if
  `GET /metrics/friends-in-frame` fails, like the species timelines. Checked in a browser against
  mocked 1-, 5-, 22- and 50-pet data at desktop and phone width; not yet checked against a real
  library.
- [#395](https://github.com/bradreimer/immich-dog-tagger/issues/395) v1.45.0 Friends in Frame
  network component ([spec](../specs/friends-in-frame.md)). `FriendsNetwork.tsx` draws every pet as
  its key thumbnail on a dark canvas (SVG edges, focusable thumbnail buttons). Hover enlarges a
  pet, lights its connections and dims the rest; hovering an edge shows "A + B / N images
  together" plus each pet's share of its own photos (`image_count`); clicking a pet moves it to
  the center with its friends fanned out by strength ("Back to all friends" or Escape returns).
  Controls: `Strong | Top 25 | All`, a minimum-together slider (only when the data has a useful
  range), and "Show more connections". Names show for the 12 most connected pets in large
  libraries; empty states cover 1 pet, 2 pets and no shared photos. Not wired into the Metrics
  page yet (#396).
- [#394](https://github.com/bradreimer/immich-dog-tagger/issues/394) v1.44.0 Friends in Frame
  graph logic ([spec](../specs/friends-in-frame.md)). Pure TypeScript under
  `ui/src/features/metrics/utils/`: `friendsGraph.ts` picks which relationships to draw (each
  pet's strongest 1-3 by library size, weak edges suppressed, `Top 25`, `All`, a minimum-together
  threshold) and sizes thumbnails; `friendsLayout.ts` is a deterministic force-directed layout that
  depends only on the data and canvas size, so it stays stable across hover, filtering and
  sessions. No UI yet (#395, #396).
- [#421](https://github.com/bradreimer/immich-dog-tagger/issues/421) v1.52.0 Pets per Library
  ([spec](../specs/pets-per-library.md)). `MetricsService.pets_per_library()` and
  `GET /metrics/pets-per-library` count detected and identified dogs and cats per Immich library
  (crops, not photos; `not_animal` crops excluded; accountless photos grouped as "Unassigned").
  The Metrics tab shows a stacked-bar "Pets per Library" card only when two or more libraries have
  detected pets.
- [#416](https://github.com/bradreimer/immich-dog-tagger/issues/416) Dogs page rows show the
  pet's key thumbnail on the left, reusing the Friends in Frame pick
  ([spec](../specs/friends-in-frame.md)). `GET /dogs` gains nullable `key_crop_id`.
- [#392](https://github.com/bradreimer/immich-dog-tagger/issues/392),
  [#393](https://github.com/bradreimer/immich-dog-tagger/issues/393) v1.43.0 Friends in Frame
  backend ([spec](../specs/friends-in-frame.md)). Each pet gets a key thumbnail: its clearest, most
  circle-friendly crop (`FriendsInFrameService.key_crop_ids`: human-confirmed first, then
  detection confidence x squareness x size). "Front-facing" is not detectable from stored data,
  so that is a proxy. `GET /metrics/friends-in-frame` derives nodes (with photo counts) and
  co-occurrence edges at read time from `PetOccurrence`; no schema change. The Metrics-tab UI
  follows in #394-#396.
- [#390](https://github.com/bradreimer/immich-dog-tagger/issues/390) v1.42.0 Look harder on
  Photo Lookup ([spec addendum](../specs/photo-lookup.md),
  [ADR-012](../adr/ADR-012-look-harder-open-vocabulary-detector.md)). A second action next to Repair
  re-detects one photo with Grounding DINO, an open-vocabulary detector, for dogs YOLO misses.
  It runs as a `look_harder` job (`PipelineJob.target_immich_asset_id`) through the same
  `AssetRepairService` flow, so cropping, OpenCLIP embedding, and classification are unchanged.
  The UI polls the job and refreshes when it finishes. `Detection.detector` records `yolo` or
  `grounding_dino` (additive migration, existing rows backfilled to `yolo`), and a batch
  `detect --force` skips photos with Look harder detections. Repair keeps using YOLO.
  `transformers` is a new dependency; the model loads lazily, and weights download once into
  `HF_HOME`. Not yet verified against the real model weights in CI (Hugging Face is
  unreachable there); the detector is covered by unit tests with a stubbed model.
- [#384](https://github.com/bradreimer/immich-dog-tagger/issues/384) v1.40.0 Job Queue times show
  in local time. Job, schedule, and classification-pass timestamps are stored as naive UTC, and the
  API sent them without an offset, so the browser read them as local time and showed the UTC clock
  value. Those response fields now use a `UtcDatetime` schema type that marks naive values as UTC,
  so responses end in `Z` and `toLocaleString()` converts them to the viewer's time zone. Stored
  data is unchanged; no migration.
- [#386](https://github.com/bradreimer/immich-dog-tagger/issues/386) v1.40.1 Stale-detection
  Repair clears the flag ([spec](../specs/stale-detection-auto-repair.md)). A repaired photo could stay
  flagged forever: Immich sometimes reports `exifImageWidth`/`exifImageHeight` already rotated, so
  the geometric check read a correct upright box as out of bounds. Detection now sets
  `Asset.upright_detected_at` (new nullable column, plain `ADD COLUMN`), and the check skips assets
  that have it; only legacy detections get the geometric test. The batch repair also counts a
  handled per-photo failure (metadata, download, or detection) as `failed` instead of `repaired`,
  using a new `AssetRepairResult.succeeded` flag, and logs the reason.
- [#387](https://github.com/bradreimer/immich-dog-tagger/issues/387) v1.41.0 Clear list also
  clears Recent Failures and moves to the Job Queue header, left of Refresh. The Recent Failures
  card read `recent_failures()`, which ignored the `visible` flag that Clear list sets, so cleared
  failures stayed on screen. That query now skips hidden jobs; rows are kept, not deleted.
- [#379](https://github.com/bradreimer/immich-dog-tagger/issues/379) v1.38.1 Derived-data Repair
  removes orphaned learned examples ([spec addendum](../specs/broken-crop-auto-repair.md)). An
  example whose crop file is gone and that no live `Crop` row references has no bounding box left
  to rebuild from, so it can never be re-embedded. `check-derived-data` used to suggest
  `import-review` for these, which only imports `cache/review/confirmed/` and can't help. Repair
  (CLI and the Overview Derived Data tile) now removes them, so missing embedding sources reach 0.
  The confirmation states how many examples will go. Examples whose path a live crop still uses
  are kept; the crop repair regenerates that file.
  [#380](https://github.com/bradreimer/immich-dog-tagger/issues/380): `detect --force`, per-photo
  Repair, and derived-data crop repair no longer delete crop files a learned example uses. New
  crops reuse the `{asset}_{index}.jpg` names, so the file moves to an `_example_` name and the
  example follows it (`services/crop_files.py`), rather than being deleted or overwritten with a
  different detection's crop.

- [#370](https://github.com/bradreimer/immich-dog-tagger/issues/370) v1.36.0 Repair removes a
  photo Immich no longer has ([spec addendum](../specs/asset-state-reconciliation.md)): Repair on a
  photo deleted in Immich used to fail with "could not refresh photo metadata" and leave it broken
  in Review. `ImmichClient.get_asset()` now raises `ImmichAssetNotFoundError` for a 400/404, and
  Repair marks the photo `REMOVED` with the same `mark_asset_removed()` helper scan reconciliation
  uses (extracted from `Scanner`). Other errors (401/403/5xx/network) and another account's photo
  never remove anything. The batch stale-detection repair counts these as `removed`. Photo Lookup
  clears a removed photo instead of re-fetching it.
- [#409](https://github.com/bradreimer/immich-dog-tagger/issues/409) v1.50.0 Removed photos lose
  their crops and review history ([spec addendum](../specs/asset-state-reconciliation.md)):
  `mark_asset_removed()` (scan reconciliation and Repair) now deletes the photo's Detection, Crop,
  classification, review history, pet occurrence, and identity-rejection rows, keeping the Asset
  row as `REMOVED`. The Library excludes `REMOVED` photos, so thumbnails that no longer load
  disappear, including ones removed before this change. Crop files a learned example uses are kept.
- #407 Immich tag/album drift: Sync now attempts the album and tag writes independently and keeps
  going past a rejected batch; new `sync --audit` (read-only drift report, exits non-zero on
  drift) and `sync --repair` (re-applies tags/albums from state.db, prunes extras, rebuilds
  `SyncedAsset`; `--no-prune` to only add)

- `sync --repair` retires photos Immich no longer has instead of failing the identity with
  `no_permission` (#413): rejected photos are checked with `get_asset()` and marked `REMOVED`.

- Deactivating a pet keeps every classification and only hides it from review (#420): pending
  items for an inactive pet leave the queue, Grouped mode and batch approval, and Reclassify
  skips its `AUTO` classifications. The Library and sync are unchanged.

## Current Milestone
v1.13.0 Feature PR Minor Version Bump ([#265](https://github.com/bradreimer/immich-dog-tagger/issues/265),
[docs/specs/feature-pr-version-bump.md](../specs/feature-pr-version-bump.md)) is **complete**. See the
Completed entry above for detail.

Previously: v1.12.0 Immich Tag Sync ([#230](https://github.com/bradreimer/immich-dog-tagger/issues/230),
[docs/specs/immich-tag-sync.md](../specs/immich-tag-sync.md)) is **complete**. Sync now also writes
each classified identity to Immich as a tag alongside the existing album, on by default. See the
Completed entry above for detail.

Previously: v1.11.0 Library as a browse-and-correct catalogue ([#196](https://github.com/bradreimer/immich-dog-tagger/issues/196),
[docs/specs/v1.11-library-browse-and-correct.md](../specs/v1.11-library-browse-and-correct.md)) is
**complete**. It reverts the Library page's primary UI to a flat, filterable, sortable, paginated
catalogue with a per-photo details panel, and lets the Review page edit any single classification
by id (the details panel's Edit link) -- see [ADR-008](../adr/ADR-008-library-flat-browse-workspace.md)
for the full reasoning, including why the cluster-approval backend below is kept rather than
deleted.

Previously: v1.8.0 Library as an approval workspace ([#139](https://github.com/bradreimer/immich-dog-tagger/issues/139),
[docs/specs/v1.8-library-approval-workspace.md](../specs/v1.8-library-approval-workspace.md)) is
**complete and released**. Scoped from
[docs/competitive-analysis-library-workflow.md](../competitive-analysis-library-workflow.md), which
compared our library workflow against the faces workflows in Lightroom Classic, Immich, and Apple
Photos and found our labeling cost scaled with the number of photos while every competitor's scaled
with the number of subjects.

Every requirement shipped: FR-1 (#140, species -> pet selection as the Library's primary axis),
FR-2/FR-3 (#141, clustering and one-action cluster approval), FR-4 (#142, per-photo selection
within a cluster), FR-5 (#143, sorting by capture date or confidence), FR-6 (#144, "not this pet"
rejection), FR-8 (#146, detection coverage), FR-9 (#149, owner-facing tagging sensitivity and
auto-reclassify), and FR-10 (#148, merging two identities). FR-7 (#145, cold-start clustering) was
dropped as not planned -- the Review tab already serves the zero-example case. FR-11 (#147, tagging
a photo the detector missed) shipped, then was descoped and removed entirely by #200: see that
entry above.

Design decisions settled in review and recorded in the spec's "Resolved decisions": cold start stays
with the Review tab; approvals settle state and never trigger an Immich sync, generalized into
[ADR-006](../adr/ADR-006-immich-operations-explicit-local-operations-on-demand.md); clustering is
agglomerative over cosine distance computed on demand, as a request-scoped read, with cluster
approval a synchronous write rather than a job (#141 measured a full 500-crop pool at ~0.3s, which
is what kept it a read); and a rejection lives in its own table rather than as a new `ReviewActions`
value.

No open questions remain. The one that outlived the release -- whether FR-8's coverage figure
should keep the headline share #146 shipped, or drop to the two plain counts review had settled on
-- was resolved in favour of leaving it as shipped: #146's denominator ("photos detection has
finished with") is better than the one that discussion assumed, it is stated on screen, and the raw
counts are still there. Recorded in the spec's "Resolved decisions".

Previously: no queued numbered milestone. v1.7.0 Pluginable Insight Providers (#110) shipped and is recorded
as completed in [docs/roadmap.md](roadmap-through-v1.57.md); #111 (cancel a running job), #116/#117 (review
page species correction, predicted-identity highlight), and #125 (version display) followed as
additional reliability/UX fixes, along with #128 (link from a review item to its original photo
in Immich). `pyproject.toml`/`uv.lock`/the API app version had lagged at 1.6.0 through all of
that; this catches them up to 1.7.0 and tags the release. #155 followed, extending #125's
version display with the short commit SHA of the build (`GIT_COMMIT` build arg baked into the
Docker image by `docker-publish.yml` on every push to `main`), so the sidebar/settings version
now changes on every merge instead of only on explicit version bumps.

## Next Work
[#342](https://github.com/bradreimer/immich-dog-tagger/issues/342) replaced `OpenClipEmbedder`
with `DogReIDEmbedder` (MegaDescriptor-L-384, a model trained via metric learning specifically for
individual animal re-identification rather than CLIP's general image-text alignment -- see
[ADR-010](../adr/ADR-010-dog-reid-embedding-model.md) and
[docs/specs/dog-reid-embeddings.md](../specs/dog-reid-embeddings.md)) behind the existing `Embedder`
protocol, with no change to `IdentityClassifier`/`ClassifierPolicy`/the review workflow. Added an
`embedding_model` column on `EmbeddingExample`/`CropClassification` (additive migration,
backfilled with a sentinel identifying the prior OpenCLIP model) and a new `reembed` pipeline
operation (`services/reembed.py`, wired into the job system, Overview's Manual Operations card,
and Job Queue) that recomputes every stored vector under the current model -- never touching
identity/confidence/source -- followed by a normal Reclassify pass; existing installs run it once
after upgrading.

A full navigation/intent UX pass across every tab filed 12 issues (#286-#297) -- sidebar/in-app
navigation defects, Overview job-list/operations consolidation, Dogs & Cats row action layout, a
Library-to-Review filter bridge, and small UX polish. All 12 have shipped, through v1.26.0:
#286 trimmed Overview's duplicate job list, deferring to Job Queue, in favor of a "View all jobs"
link; #287 fixed the sidebar not highlighting Dogs & Cats on a pet's Insights sub-route; #288
visually separated Insights from Dogs & Cats' management actions (superseded by #295's fuller
overflow-menu redesign, per that issue's own noted overlap); #289 let a Library filter selection
open a matching Review queue, extending `GET /review` with species/identity/captured-date params
alongside the existing reason filters; #290 fixed Review's "Back to Library" links forcing a full
page reload instead of SPA navigation; #291 added a manual "Learn" trigger to Overview's Manual
Operations card, and #292 removed the now-redundant Reclassify/Run Pipeline header shortcuts once
that card covered all four operations; #293 threads before/after stale-detection counts into the
Repair result message (and fixed the result card unmounting itself once a full repair flipped
diagnostics healthy); #294 restyled Deactivate off destructive-red with a lightweight confirm, and
#295 moved Merge and Deactivate into an overflow menu (introducing a small `DropdownMenu` wrapper
over `@base-ui/react`'s Menu primitive, already a project dependency) with a visible unsaved-name
indicator on Rename; #296 linkified doc URLs embedded in job failure messages; #297 linked Metrics'
species timeline legend entries to each pet's Insights page. `pyproject.toml`/`uv.lock` lagged
behind the first two `user-story` merges (#286, #288) -- the version-bump CI check caught it after
the fact rather than before -- and was caught up in a small chore commit; every subsequent
`user-story` issue in the batch carried its own bump.

#319 fixed intermittent `QueuePool limit ... connection timed out` 500s on `/diagnostics` and
`/jobs` (recurrence of the class of bug fixed in #164/#277/#317, which had already sized the pool
to 20+20 and given `/diagnostics`' filesystem scan its own short-lived session). Root cause was in
the UI, not the pool: Overview and Job Queue each poll `GET /jobs` + `GET /diagnostics` every 3s
while jobs are active via `setInterval`, which fires on a fixed clock regardless of whether the
previous poll is still in flight -- a single slow response (e.g. a running pipeline job competing
for CPU/DB) let the next tick's requests stack on top of it, and every tick after that added more
overlapping requests until the pool was exhausted. Both pages now use a new shared `usePolling`
hook (`ui/src/lib/usePolling.ts`) that waits for each poll to settle before scheduling the next,
capping in-flight polls per mounted page at one regardless of backend latency.

No queued numbered milestone -- v1.13.0 (#265) shipped complete, no open questions. v1.12.0 (#230)
also shipped complete, no open questions. v1.11.0 (#196) also shipped complete, with one open
question left in its spec: what becomes of the cluster-approval workspace UI removed from the
Library page (a separate page, a second tab, or left unreachable until there's a concrete need).
v1.10.0 (#183)
also shipped complete, including its own open question (FR-6-style "reject to no pet" from the
confirmed view was considered and left out of scope; see that spec's Open questions).

Loose threads, none of them blocking: #146's coverage figure is a share while
review settled on two plain counts (spec Open questions); and whether confirmed pets should
also be written to Immich's People surface, rather than only albums and (as of #230) tags, remains
an open ADR-sized question, deliberately out of v1.8.0's and #230's scope.

New: [docs/specs/automation-schedule-settings.md](../specs/automation-schedule-settings.md) scopes
moving Automation Schedules off Overview and into Settings, replacing the free-form
name+operation+cron builder with a fixed per-operation enable toggle + cron field in collapsible
sections (mirroring Immich's own Settings job-schedule pattern). Tracked as
[#188](https://github.com/bradreimer/immich-dog-tagger/issues/188).

New: [docs/specs/category-correction-consistency.md](../specs/category-correction-consistency.md)
scopes an explicit "Unknown" correction option (Review's identity chooser and Photo Lookup's
per-detection controls) and keeping Photo Lookup's species/identity controls visible regardless of
a detection's current category -- written but never linked to a tracking issue until this cleanup
pass found it. Tracked as
[#344](https://github.com/bradreimer/immich-dog-tagger/issues/344).

Otherwise, v1.7.0's own explicitly-deferred items (see spec Non-goals): On This Day and a Pet World
Tour map -- Best Friends (pet-to-pet co-occurrence) shipped as `BestFriendProvider` in #269. Each
remaining item becomes a new provider under the architecture #110 landed, not a core change.
Otherwise: improved reference-example selection, reference-set
curation workflows, and confidence analysis (see docs/roadmap.md "Active Learning Improvements"),
v1.5's own open questions (owner-tunable decay scale/floor, reporting how many reclassified items
changed identity specifically due to temporal weighting), or extending #111's cancel-while-running
support to `reclassify` (already batches the same way; deliberately left out of #111 to keep that
change smaller).

- [#346](https://github.com/bradreimer/immich-dog-tagger/issues/346) v1.34.0 multi-Immich-account
  support: scan, download, and sync run per configured Immich account, while identity,
  classification, review, and Insights stay fully shared across every account -- correcting a dog
  in one account's photos improves recognition of that same dog in another account's photos
  automatically. Builds directly on [#348](https://github.com/bradreimer/immich-dog-tagger/issues/348)'s
  `Config.accounts`: a new `ImmichAccount` table (name only, no credential -- resolved against
  `Config.accounts` by exact name match) gives `Asset`/`SyncedAsset`/`PipelineJob`/
  `PipelineSchedule` a stable `account_id` to carry; `Scanner`/`Downloader`/`SyncService` all take
  an `account_id` and only ever touch that account's own assets/Immich library.
  `AccountService.sync_from_config()` runs at API/CLI startup, upserting a DB row per configured
  account and backfilling every pre-existing `Asset` (from before this feature existed) onto an
  implicit `"default"` account -- an existing single-account install needs zero changes to keep
  working. The CLI's `scan`/`download`/`sync`/`pipeline` commands gained an optional
  `--account <name>`; omitted, they loop over every configured account with per-account failure
  isolation (one account's Immich outage doesn't block the others), the same pattern
  `SyncService`'s per-identity isolation (issues #243/#259) already established. Fixed a bug this
  work surfaced along the way: `Scanner`'s full-scan removal-reconciliation had no account scoping
  at all, so (before this fix) scanning one account's library would have seen every *other*
  configured account's assets as "not in this scan's result" and incorrectly marked them
  `REMOVED` -- caught by a regression test before it ever shipped, not in production.
  `GET /api/settings` and a new `GET /api/accounts` list configured account names (never a
  credential, matching the existing `immich_api_key` write-only convention); `GET /api/library` and
  `GET /api/review` accept an `account_id` filter and every item response carries an `account`
  field alongside its capture date and location. Job/schedule creation accept an optional
  `account_id` for the three account-scoped operations (scan/sync/full_pipeline); a schedule left
  unpinned resolves to the default account rather than fanning out to every configured account --
  a deliberately scoped-down v1 of FR-6 (see the spec's Open Questions) to avoid touching the
  scheduler's existing due-occurrence dedup logic. UI: the Settings page lists configured accounts;
  Library/Review/Photo Lookup account display and filtering, and a Jobs/Schedules account picker,
  are backend-complete (query params and response fields all wired) but deferred to a follow-up
  UI-only PR, since the API surface needs no further changes to support them. See
  [docs/specs/multi-immich-account-sync.md](../specs/multi-immich-account-sync.md).
- [#354](https://github.com/bradreimer/immich-dog-tagger/issues/354) UI-only follow-up to #346's
  FR-7: the Review card, Library detail panel, and Photo Lookup page now name a photo's configured
  Immich account alongside its capture date (and location, where already shown). No backend
  changes -- `account` was already on every `GET /api/review`/`GET /api/library`/
  `GET /api/photo-lookup/{id}` response; only the TypeScript types and the three display components
  were missing it. Shown only when more than one account is configured (`GET /api/settings`'s
  `accounts.length > 1`), so a legacy single-account install looks exactly as it did before --
  matching the parent spec's backward-compatibility acceptance criterion. Account filter UI and a
  Jobs/Schedules account picker remain separate, not-yet-scoped follow-ups.
- [#426](https://github.com/bradreimer/immich-dog-tagger/issues/426) a full-pipeline job with no
  account selected (created from the API, or from a schedule left unpinned) now runs against every
  configured Immich account in turn, matching the CLI's existing `pipeline` fan-out and
  [spec FR-3](../specs/multi-immich-account-sync.md), instead of resolving to the first account only
  (which left a second account's photos permanently unscanned). A job pinned to an `account_id`
  still runs just that account. One account's failure (bad key, network error) is logged and named
  in the job's progress messages and `failed_accounts` count, and does not stop the others; the job
  only fails if every account fails. Single-account and legacy `IMMICH_API_KEY` installs are
  unchanged. This reverses #346's deliberately scoped-down "unpinned resolves to the default
  account" behavior for `full_pipeline`; scan and sync followed in #428.

## Workflow Notes
- New features should begin with a spec in docs/specs/ -- but only once there's a concrete
  capability to scope; an idea that isn't scoped yet belongs in a GitHub Issue ("Feature Request"
  template), not a new spec file.
- Every spec must be linked from the GitHub Issue that tracks its implementation (see the "User
  Story" or "Bug Report" issue templates' "Related spec" field). A 2026-09-19 cleanup pass
  (docs/specs/, docs/tickets/, docs/validation/) removed seven specs that were never linked to an
  issue and duplicated already-shipped work (active-learning-workflow-refinements,
  browser-review-ux-improvements, deployment-release-automation,
  immich-synchronization-enhancements, learning-system, reference-example-management,
  review-workflow), and found two more that had shipped or were still open with no issue --
  retroactively documented as #208 above and filed as #344, respectively. docs/tickets/ and
  docs/validation/ needed no changes: ticket tracking already lives entirely in GitHub Issues (see
  docs/tickets/README.md), and the validation reports under docs/validation/ are historical release
  evidence, not tickets.
- Implementation-sized work should be captured as a GitHub Issue (see the "User Story" or "Bug
  Report" issue templates; use "Feature Request" for an unscoped idea first).
- Documentation should be updated alongside code changes.

## Known Issues
- Some pipeline status counters may need future cleanup.
- Endpoint-level API auth is not implemented yet.
- DT-1008's scale validation used synthetic-scale regression tests rather than a literal 30,000-real-image run (no GPU/Immich instance in the development environment); a real-library run is recommended before relying on it at that scale in production.
- [#428](https://github.com/bradreimer/immich-dog-tagger/issues/428) the standalone Scan and Sync
  jobs now fan out the same way as `full_pipeline` (#426): an unpinned job runs against every
  configured Immich account in turn, a job pinned to an `account_id` runs just that account, and
  single-account/legacy installs are unchanged. The per-account loop with failure isolation (named
  in progress messages and a `failed_accounts` count; the job fails only if every account fails;
  cancel honored between accounts) is now one shared helper, `_run_for_each_account`, used by all
  three handlers. Sync results are totaled across accounts. There is no standalone download job
  (download runs inside `full_pipeline`).
