# Library batch tagging

Tracking issue: [#437](https://github.com/bradreimer/immich-dog-tagger/issues/437).
Side panel: [#463](https://github.com/bradreimer/immich-dog-tagger/issues/463).

## Purpose

Let the owner fix several wrong labels from the Library grid, instead of opening each photo.

## User story

As an owner tidying up a large library, I want to select several photos and set their pet in one
step, so that correcting mistakes doesn't take longer than finding them.

## Goals

- Correct any mix of reviewed and unreviewed photos without leaving the Library.
- Say exactly what changed and what didn't.
- Select and set photos from anywhere on the page, without scrolling back to the top.

## Non-goals

- Selecting photos across pages, or everything that matches a filter.
- Changing species in a batch.
- Undoing a batch in one step.

## Requirements

- **Select photos** turns on selection. Selecting a photo toggles it, Shift+click selects a range,
  and **Select page** selects every photo shown. **Done** or Escape leaves selection.
- **Select more** in the side panel of an open photo turns on selection with that photo already
  selected, so a Shift+click selects the range from it.
- The owner sets the selection to one active pet, or to Unknown, which removes the pet. The pets
  are in one dropdown, and choosing one applies right away.
- The side panel of an open photo has the same dropdown, for pets of that photo's species. It's
  left out for photos marked as not a dog or cat. This replaces the "no inline correction" non-goal
  in [v1.11](v1.11-library-browse-and-correct.md).
- On wide screens, the selection controls and the result message are in the side panel, which stays
  in view while the grid scrolls. On narrow screens, they stay at the top of the window.
- The dropdown is the side panel's only prominent control. Other actions are plain text links.
- Setting a pet keeps the owner's scroll position.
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
- Given an open photo, choosing a pet in the side panel sets that photo only.
- Given an open photo, **Select more** and then a Shift+click selects every photo between the two.
- Given a failed request, the selection stays so the owner can try again.

## Open questions

- Whether selection should extend across pages. Wait for feedback on this version.
