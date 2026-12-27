#!/usr/bin/env bash
# Check every version first, including images left by a partial run.
set -euo pipefail
for component in backend web postgres; do
  name="${GITHUB_REPOSITORY,,}-$component"
  token=$(curl --fail --silent --show-error --user "$GITHUB_ACTOR:$GH_TOKEN" \
    "https://ghcr.io/token?service=ghcr.io&scope=repository:$name:pull,push" |
    jq -er '.token | strings | select(length > 0)')
  body="$RUNNER_TEMP/$component-manifest.json"
  status=$(curl --silent --show-error --output "$body" --write-out '%{http_code}' \
    --header "Authorization: Bearer $token" \
    --header 'Accept: application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json' \
    "https://ghcr.io/v2/$name/manifests/0.3.0")
  if [[ "$status" != 404 ]] || ! jq -e '
      (.errors | length > 0) and
      all(.errors[]; .code == "MANIFEST_UNKNOWN" or .code == "NAME_UNKNOWN")
    ' "$body" >/dev/null; then
    echo "Cannot confirm ghcr.io/$name:0.3.0 is unused (HTTP $status)" >&2
    exit 1
  fi
done
