# Releases and image publishing

Tracking issues: [#436](https://github.com/bradreimer/immich-dog-tagger/issues/436),
[#442](https://github.com/bradreimer/immich-dog-tagger/issues/442). Decision record:
[ADR-013](../adr/ADR-013-release-prs-and-channels.md). Replaces
[feature-pr-version-bump.md](feature-pr-version-bump.md).

## Purpose

Give each published image a version that tools can order, that people can read release notes for,
and that always means the same build.

## User story

As someone running the published images, I want semantic version tags and release notes, so that
Renovate or I can choose when to upgrade and what to roll back to.

## Goals

- Releases are deliberate: merging a release pull request publishes one.
- The version comes from commit history, not from someone remembering to edit a file.
- An image is tested and scanned before any tag points at it.
- A version contains exactly the dependencies in `uv.lock` and `ui/package-lock.json`.

## Non-goals

- arm64 images.
- Maintaining older release lines. Fixes ship in the next release.
- Prereleases. The `edge` tag serves that purpose.

## Requirements

### Versioning

- Pull request titles follow [Conventional Commits](https://www.conventionalcommits.org/), and CI
  checks them. The title becomes the squash commit subject.
- `fix:` bumps the patch version, `feat:` the minor version, and `!` or a `BREAKING CHANGE:`
  footer the major version.
- A change is breaking when an existing deployment needs manual action to upgrade, such as
  editing a compose file or a configuration value.
- release-please keeps one release pull request open that updates `pyproject.toml`, `uv.lock`,
  and `CHANGELOG.md`. Merging it creates the `vX.Y.Z` tag and the GitHub Release.

### Image tags

| Tag | Points at | Moves |
| --- | --- | --- |
| `X.Y.Z` | One release | Never |
| `X.Y`, `X` | The newest release in that line | On release |
| `latest` | The newest release | On release |
| `edge` | The newest commit on `main` | On every push to `main` |
| `sha-<short>` | One commit on `main` | Never |

The backend and UI images always carry the same tags. Neither is tagged unless both built and
passed the checks.

### Image contents

- Both images are built from lockfiles, on base images pinned by digest.
- Images are pushed by digest, scanned, and only then tagged. A critical vulnerability that
  already has a fix blocks tagging. Pull requests run the same scan, so problems show up before
  merging. An alert that doesn't apply can be ignored in `.grype.yaml`, with the reason.
- Every image has an SBOM and a signed provenance attestation.
- Both containers run as a non-root user. A deployment whose compose file still overrides the
  backend entrypoint keeps running as root, exactly as before, until it adopts the new file.
- Data directories created by an older, root-run container are handed to the new user on startup.

### Release assets

- Each GitHub Release includes the compose files, `config.example.json`, and `.env.example` (as
  `example.env`) that match it.

## Acceptance criteria

- Given a merged `feat:` pull request, the open release pull request proposes the next minor
  version and lists the change.
- Given a merged release pull request, both images are published as `X.Y.Z`, `X.Y`, `X`, and
  `latest`, and the running app reports `X.Y.Z`.
- Given a push to `main` that isn't a release, `latest` doesn't move and `edge` does.
- Given an existing `X.Y.Z` tag, publishing different contents under it fails.
- Given a failed test, build, or scan of either image, no tag moves for either image.

## Open questions

None. The licensing question is settled in [ADR-014](../adr/ADR-014-agpl-license.md).
