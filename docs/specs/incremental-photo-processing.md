# Incremental photo processing

Tracking issue: [#440](https://github.com/bradreimer/immich-dog-tagger/issues/440)

## Purpose

Make routine **Process new photos** runs fast on a stable library by asking Immich only for photos
added or changed since the last successful scan, while keeping a full sync available on demand.

## User story

As a Dog Tagger operator with a stable, fully processed library,
I want **Process new photos** to run an incremental sync by default, with an option to run a full
sync,
so that routine runs finish quickly while I can still force a complete pass when I need one.

## Background

Before this change, every scan paged through **every** Immich asset
(`POST /api/search/metadata`) and diffed the whole result against `state.db`. Downstream stages
(download, detect, embed, classify) already skip completed work, so on a stable library almost all
of a run's time went to listing assets that hadn't changed.

A full listing is also what lets a scan notice photos deleted in Immich: assets in `state.db` that
are missing from the complete result set move to `REMOVED` (issue #194). A partial listing can't
do that safely, for the same reason a `--limit` run doesn't.

## Goals

- Incremental is the default for `full_pipeline` and `scan`, from the UI, the API, schedules, and
  the CLI.
- A full sync stays one click (or one flag) away.
- No gaps: a photo added or changed in Immich is always picked up by the next incremental run.
- Each run records which mode it used, visible on the Jobs page.

## Non-goals

- Detecting Immich deletions during an incremental run. That still needs a full sync.
- Changing how downstream stages decide what's left to do.
- Changing **Publish labels back to Immich** (`sync`).
- A per-schedule "full sync" setting. Schedules run incrementally (see Open questions).

## Requirements

### FR-1: Scan watermark

`state.db` stores one scan watermark per Immich account (table `scan_watermarks`). The watermark is
the UTC time at which the last **successful, unlimited** scan of that account **started**.

- Recording the start time, not the end time, means photos that change while a scan runs are
  caught by the next one.
- A scan that's cancelled, fails, or runs with `limit` doesn't change the watermark.
- Both full and incremental scans advance it.
- The table is new, so existing databases gain it through `create_all`. No existing row changes.

### FR-2: Incremental scan

An incremental scan lists only assets whose Immich `updatedAt` is after
`watermark - 10 minutes`, using `/api/search/metadata`'s `updatedAfter` filter. The overlap absorbs
clock skew between Dog Tagger and Immich; re-processing an already-known asset is idempotent.

- If the account has no watermark yet, the scan runs as a full scan.
- An incremental scan never marks any asset `REMOVED`.

### FR-3: Full scan

A full scan lists every asset and reconciles deletions, exactly as before this change.

### FR-4: Mode selection

- `PipelineJob` gains a `full_scan` flag (default `false`), stored with the job so queued jobs keep
  their mode. Existing jobs read as `false`.
- `POST /api/jobs` accepts `full_scan` (default `false`). It's rejected with `400` for operations
  other than `scan` and `full_pipeline`.
- Job responses include `full_scan`.
- CLI: `dog-tagger scan` and `dog-tagger pipeline` are incremental by default and accept `--full`.
- Scheduled runs are incremental.

### FR-5: UI

- The Overview **Process new photos** card keeps **Run** as the primary action, now incremental.
- A secondary **Full sync** button on the same card queues a full run.
- The card description says what each does, including that only a full sync picks up photos
  deleted in Immich.
- The Jobs page labels a full run as "Full Pipeline · full sync" (or "Scan · full sync").

## Acceptance criteria

- Given an account with a watermark, **Run** lists only assets updated after the watermark minus
  the overlap.
- Given an account with no watermark, **Run** performs a full scan and saves a watermark on
  success.
- **Full sync** lists every asset and reconciles deletions.
- An incremental run never marks an asset `REMOVED`.
- A cancelled, failed, or limited scan doesn't advance the watermark.
- Each account keeps its own watermark.
- Scheduled `full_pipeline` runs are incremental.
- The CLI is incremental by default and accepts `--full`.
- The Jobs page shows which runs were full syncs.
- Reviewed labels and learning examples are unaffected by either mode.

## Open questions

- Should schedules offer "full sync every N days" so deletions reconcile without a manual run?
- Immich bumps `updatedAt` on metadata edits; confirm it also does for face/people changes. If not,
  people data for unchanged photos refreshes only on a full sync, which is acceptable for now.
