#!/usr/bin/env bash
set -euo pipefail

[[ "$GITHUB_REF" == refs/tags/v0.1.0 ]]
[[ "$APPROVED_COMMIT" =~ ^[0-9a-f]{40}$ ]]
[[ "$APPROVED_COMMIT" == "$GITHUB_SHA" ]]
[[ "$(git rev-parse HEAD)" == "$APPROVED_COMMIT" ]]

api="repos/$GITHUB_REPOSITORY/git"
main=$(gh api "$api/ref/heads/main" --jq .object.sha)
[[ "$main" == "$APPROVED_COMMIT" ]]
ref=$(gh api "$api/ref/tags/v0.1.0" --jq '.object | .type + " " + .sha')
if [[ "$ref" == tag\ * ]]; then
  ref=$(gh api "$api/tags/${ref#tag }" --jq '.object | .type + " " + .sha')
fi
[[ "$ref" == "commit $APPROVED_COMMIT" ]]
echo "Verified v0.1.0 at main commit $APPROVED_COMMIT"
