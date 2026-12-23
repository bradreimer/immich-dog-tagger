#!/usr/bin/env bash
# CI check: a pull request title must be a Conventional Commit, because it becomes the squash
# commit subject that release-please reads to pick the next version. See
# docs/specs/release-and-image-publishing.md.
#
# Usage: check_pr_title.sh "<title>"

set -euo pipefail

title="${1:-}"
types='feat|fix|perf|revert|docs|refactor|test|build|ci|chore'
pattern="^(${types})(\([a-z0-9._/-]+\))?!?: [^ ].*$"

if [[ "${title}" =~ ${pattern} ]]; then
  echo "OK: ${title}"
  exit 0
fi

echo "::error::Pull request title '${title}' is not a Conventional Commit." \
  "Use 'type(scope): summary', where type is one of: ${types//|/, }." \
  "Add '!' before the colon for a change that needs manual action to upgrade."
exit 1
