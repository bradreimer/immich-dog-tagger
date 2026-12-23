# Current status

This page covers what's in progress and what's known to be missing. For what shipped, see the
[changelog](../CHANGELOG.md), or the [history through v1.57.0](archive/status-through-v1.57.md).

## In progress

- Publishing the first release through a release pull request
  ([#436](https://github.com/bradreimer/immich-dog-tagger/issues/436)). The setup steps are in
  [development-workflow.md](development-workflow.md#one-time-setup).

## Known issues

- The backend image includes Ultralytics, which is licensed under AGPL-3.0, while this project is
  MIT. Whether to relicense or replace the detector is undecided.
- The app has been validated with synthetic data at the scale of 30,000 photos, not with a real
  library of that size on the maintainer's hardware.
- Some pipeline status counters may need cleanup.
- Images are published for amd64 only.
