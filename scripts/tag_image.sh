#!/usr/bin/env bash
# Points tags at an image that was already pushed by digest.
#
# Full-version tags (X.Y.Z) never move: if one exists with a different digest, this fails
# rather than changing what a published version contains.
#
# Usage: tag_image.sh <image> <digest> <version>   # X.Y.Z, X.Y, X, latest
#        tag_image.sh <image> <digest> --edge <commit sha>   # edge, sha-<short>

set -euo pipefail

image="${1,,}"
digest="$2"

if [[ "$3" == "--edge" ]]; then
  tags=("sha-${4:0:7}" edge)
else
  version="$3"
  if [[ ! "${version}" =~ ^([0-9]+)\.([0-9]+)\.[0-9]+$ ]]; then
    echo "error: '${version}' is not X.Y.Z" >&2
    exit 1
  fi
  major="${BASH_REMATCH[1]}"
  minor="${BASH_REMATCH[2]}"

  existing=$(docker buildx imagetools inspect "${image}:${version}" \
    --format '{{ .Manifest.Digest }}' 2>/dev/null || true)
  if [[ -n "${existing}" && "${existing}" != "${digest}" ]]; then
    echo "error: ${image}:${version} is already published as ${existing}" >&2
    exit 1
  fi

  tags=("${version}" "${major}.${minor}" "${major}" latest)
fi

args=()
for tag in "${tags[@]}"; do
  args+=(--tag "${image}:${tag}")
done

docker buildx imagetools create "${args[@]}" "${image}@${digest}"
echo "Tagged ${image}@${digest}: ${tags[*]}"
