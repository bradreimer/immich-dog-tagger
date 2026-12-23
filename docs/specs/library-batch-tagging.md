# Library batch tagging

Tracking issue: [#437](https://github.com/bradreimer/immich-dog-tagger/issues/437).

## Purpose

Let the owner fix several wrong labels from the Library grid, instead of opening each photo.

## User story

As an owner tidying up a large library, I want to select several photos and set their pet in one
step, so that correcting mistakes doesn't take longer than finding them.

## Goals

- Correct any mix of reviewed and unreviewed photos without leaving the Library.
- Say exactly what changed and what didn't.

## Non-goals

- Selecting photos across pages, or everything that matches a filter.
- Changing species in a batch.
- Undoing a batch in one step.

## Requirements

- **Select photos** turns on selection. Selecting a photo toggles it, Shift+click selects a range,
  and **Select page** selects every photo shown. **Done** or Escape leaves selection.
- The owner sets the selection to one active pet, or to Unknown, which removes the pet.
- Each change is an ordinary correction, with the same review history, learned example, and
  automatic Reclassify as correcting one photo. Immich changes on the next sync
  ([ADR-006](../adr/ADR-006-immich-operations-explicit-local-operations-on-demand.md)).
- Photos are skipped, and the reason shown, when their species differs from the pet's, when
  they're marked as not a dog or cat, or when a review already set that pet.
- `POST /library/tag` accepts at most 1,000 photos, and saves in groups so the database isn't
  locked for the whole request. It learns from each photo's stored embedding, and never holds the
  lock while the embedding model runs
  ([#458](https://github.com/bradreimer/immich-dog-tagger/issues/458)).
- Changing the page, filter, or sort order clears the selection.

## Acceptance criteria

- Given a mix of reviewed and unreviewed photos, applying a pet sets all of them.
- Given a cat in a selection set to a dog, the dogs change and the cat is reported as skipped.
- Given Unknown, the photos no longer have a pet and no longer serve as learned examples.
- Given a failed request, the selection stays so the owner can try again.

## Open questions

- Whether selection should extend across pages. Wait for feedback on this version.
