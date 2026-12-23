# ADR-014: License the project under AGPL-3.0

## Status

Accepted. Implements [#456](https://github.com/bradreimer/immich-dog-tagger/issues/456).

## Context

The project was MIT licensed, but the detector uses Ultralytics YOLO, which is AGPL-3.0. The
published backend image includes both, so the image as a whole has to follow AGPL-3.0. A README
that says only "MIT" misleads anyone who reuses the images.

## Decision

- License the project under AGPL-3.0 (`AGPL-3.0-only`), starting with the first release after
  1.57.0.
- Include the license text in both images, and link from the web UI to the source of the running
  version.

## Alternatives considered

- **Stay MIT and replace the detector**, for example with RT-DETRv2. This gives other people the
  most freedom, but detection quality needs to be validated on real libraries first.
- **Stay MIT and explain that the images are AGPL-3.0.** This is allowed, but it's easy to
  misread, and the app doesn't work without the AGPL-3.0 part.
- **Buy an Ultralytics Enterprise License.** This is meant for closed-source products.

## Consequences

- Anyone can still use, change, and sell the app. Anyone who distributes it, or lets other people
  use a modified version over a network, has to offer them the source under AGPL-3.0.
- Code already published under MIT stays available under MIT.
- Some companies don't allow AGPL-3.0 software.
- If the detector is replaced later, the project can move back to a permissive license. Outside
  contributions made in the meantime would need their authors' agreement.
- New dependencies must have licenses that are compatible with AGPL-3.0.
