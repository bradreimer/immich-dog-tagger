"""Single source of truth for the running application version.

Reads from installed package metadata (populated from `pyproject.toml` at build/install
time) instead of duplicating the version string as a separate literal.

Release images report exactly the version they are tagged with, e.g. `1.58.0`. Images built
from an unreleased commit on `main` (the `edge` tag) bake in that commit through the
`GIT_COMMIT` build arg (see `.github/workflows/publish-images.yml`), and it's appended as a
PEP 440 local version segment, e.g. `1.58.0+a1b2c3d`: the last release, plus the exact commit
the container was built from.
"""

import os
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _installed_version

_FALLBACK_VERSION = "0.0.0-dev"
_COMMIT_SHA_LENGTH = 7


def get_version() -> str:
    try:
        base_version = _installed_version("immich-dog-tagger")
    except PackageNotFoundError:
        base_version = _FALLBACK_VERSION

    commit = os.environ.get("GIT_COMMIT", "").strip()
    if commit:
        return f"{base_version}+{commit[:_COMMIT_SHA_LENGTH]}"
    return base_version
