# Changelog

This file is updated automatically when a release is published.

## [1.59.0](https://github.com/bradreimer/immich-dog-tagger/compare/v1.58.0...v1.59.0) (2026-12-24)


### Features

* **library:** select and set photos from the side panel ([#464](https://github.com/bradreimer/immich-dog-tagger/issues/464)) ([9963ae2](https://github.com/bradreimer/immich-dog-tagger/commit/9963ae23ccabc8a8126a7389f1142250f9d78b0c)), refs [#463](https://github.com/bradreimer/immich-dog-tagger/issues/463)

## [1.58.0](https://github.com/bradreimer/immich-dog-tagger/compare/v1.57.0...v1.58.0) (2026-12-23)


### Features

* **auth:** support an optional password for the API and web UI ([#444](https://github.com/bradreimer/immich-dog-tagger/issues/444)) ([71d2740](https://github.com/bradreimer/immich-dog-tagger/commit/71d27402412176dedc9a9f93ebba6cece1084085))
* **database:** back up state.db before upgrades and refuse newer schemas ([#443](https://github.com/bradreimer/immich-dog-tagger/issues/443)) ([71d2740](https://github.com/bradreimer/immich-dog-tagger/commit/71d27402412176dedc9a9f93ebba6cece1084085))
* **docker:** build from the lockfile and run as a non-root user ([#442](https://github.com/bradreimer/immich-dog-tagger/issues/442)) ([71d2740](https://github.com/bradreimer/immich-dog-tagger/commit/71d27402412176dedc9a9f93ebba6cece1084085))
* **library:** set the pet for several photos at once ([#437](https://github.com/bradreimer/immich-dog-tagger/issues/437)) ([71d2740](https://github.com/bradreimer/immich-dog-tagger/commit/71d27402412176dedc9a9f93ebba6cece1084085))
* **release:** publish semver images through release pull requests ([#436](https://github.com/bradreimer/immich-dog-tagger/issues/436)) ([71d2740](https://github.com/bradreimer/immich-dog-tagger/commit/71d27402412176dedc9a9f93ebba6cece1084085))
* relicense the project under AGPL-3.0 ([#456](https://github.com/bradreimer/immich-dog-tagger/issues/456)) ([de62596](https://github.com/bradreimer/immich-dog-tagger/commit/de62596ab5b3d31f0e31bdb5aec6a50b01f69264))


### Bug fixes

* **backup:** keep the most recent changes in the rollback copy when restoring ([#443](https://github.com/bradreimer/immich-dog-tagger/issues/443)) ([71d2740](https://github.com/bradreimer/immich-dog-tagger/commit/71d27402412176dedc9a9f93ebba6cece1084085))
* **deps:** update dependencies to their latest stable versions ([#461](https://github.com/bradreimer/immich-dog-tagger/issues/461)) ([738259f](https://github.com/bradreimer/immich-dog-tagger/commit/738259ffb08dc12b846ec8e4ca3aade6335cde3a))
* **deps:** update Pillow, OpenCV, and certifi for security fixes ([de62596](https://github.com/bradreimer/immich-dog-tagger/commit/de62596ab5b3d31f0e31bdb5aec6a50b01f69264))
* **docker:** use a patched nginx base image for the web UI ([de62596](https://github.com/bradreimer/immich-dog-tagger/commit/de62596ab5b3d31f0e31bdb5aec6a50b01f69264))
* **library:** stop batch corrections from locking the database ([#459](https://github.com/bradreimer/immich-dog-tagger/issues/459)) ([4fccd9f](https://github.com/bradreimer/immich-dog-tagger/commit/4fccd9fc9faf9e3fa7ad753896702865cee8d2e8)), refs [#458](https://github.com/bradreimer/immich-dog-tagger/issues/458)
* **release:** match the FFmpeg scan exceptions when publishing ([#462](https://github.com/bradreimer/immich-dog-tagger/issues/462)) ([59a5852](https://github.com/bradreimer/immich-dog-tagger/commit/59a58521b8b1210cdaf825239bb4dc1a9034a21f))

## 1.57.0 and earlier

See the [status history](docs/archive/status-through-v1.57.md) and
[roadmap history](docs/archive/roadmap-through-v1.57.md).
