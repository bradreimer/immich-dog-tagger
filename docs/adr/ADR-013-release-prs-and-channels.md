# ADR-013: Publish releases through release pull requests

## Status

Accepted. Implements [#436](https://github.com/bradreimer/immich-dog-tagger/issues/436).

## Context

Every push to `main` was published as `latest`. The only other tag was the commit SHA, which has
no order, so tools such as Renovate had nothing to follow and every merge reached every user
immediately. The version was bumped by hand in feature pull requests, and git tags stopped at
`v1.8.0`.

## Decision

- Use [release-please](https://github.com/googleapis/release-please) to derive versions from
  Conventional Commits and to keep a release pull request open. Merging it is the release.
- Publish two channels: versioned images plus `latest` for releases, and `edge` for `main`.
- Push images by digest, test and scan them, then tag both images together.
- Treat a published `X.Y.Z` tag as immutable.

## Alternatives considered

- **Version every push to `main`**, using the commit count as the patch number (the proposal in
  #436). It needs no bot pull request and gives Renovate something to follow, but every merge
  becomes a release, with no release notes and no point at which someone decides it's ready.
- **Bump the version in every pull request.** Parallel pull requests conflict, and it's easy to
  forget. The previous CI check only covered feature work.
- **Push git tags by hand.** Simple, but the version in `pyproject.toml`, the tag, and the
  changelog can drift apart, which is how tags stopped at `v1.8.0`.

## Consequences

- `latest` now changes only on a release. People who want every merge switch to `edge`.
- Pull request titles matter, so CI checks them, and pull requests should be squash merged.
- Pull requests opened with the default Actions token don't trigger CI. A small GitHub App
  avoids this. Without it, closing and reopening the release pull request starts the checks.
- `scripts/bump_minor_version.sh` and its CI check are gone.
