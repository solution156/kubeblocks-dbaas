#!/usr/bin/env bash
# Run from trusted CI configuration with an immutable DBaaS checkout.
set -euo pipefail
: "${DBAAS_CODE_DIR:?}" "${DBAAS_ENVIRONMENT:?}" "${DBAAS_PROJECT:?}"
[[ "${CI_PIPELINE_SOURCE:-}" == merge_request_event ]]
[[ "${CI_MERGE_REQUEST_TARGET_BRANCH_NAME:-}" == main ]]
[[ "${CI_MERGE_REQUEST_TARGET_PROJECT_ID:-}" == "$CI_PROJECT_ID" ]]
[[ "${CI_MERGE_REQUEST_SOURCE_PROJECT_ID:-}" == "$CI_PROJECT_ID" ]]

git -C "$CI_PROJECT_DIR" fetch --no-tags origin refs/heads/main:refs/remotes/origin/main
cd "$DBAAS_CODE_DIR"
python3 -m dbaas.gitops --environment "$DBAAS_ENVIRONMENT" --project "$DBAAS_PROJECT" \
    check-mr "$CI_PROJECT_DIR" refs/remotes/origin/main "$CI_COMMIT_SHA" \
    --gitlab-id "$CI_PROJECT_ID"
