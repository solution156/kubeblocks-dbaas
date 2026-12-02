#!/usr/bin/env bash
# Run from repo root only against a dedicated, preapproved drill source.
set -euo pipefail
umask 077
if [[ $# != 4 ]]; then
  printf '%s\n' 'Usage: restore-drill.sh KUBE_CONTEXT ENVIRONMENT PROJECT DRILL_SETTINGS' >&2
  exit 2
fi
context="$1"
environment="$2"
project="$3"
settings="$4"
k=(kubectl --context "$context")
work=$(mktemp -d)
printf 'Evidence directory: %s\n' "$work"
for stage in repo source backup restore; do
  python3 -m dbaas.postgresql_ops --environment "$environment" --project "$project" \
    --settings "$settings" "$stage" > "$work/$stage.json"
done
mapfile -t identifiers < <(python3 - "$work" <<'PY'
import json
from pathlib import Path
import sys
root = Path(sys.argv[1])
def get(stage):
    return json.loads((root / f"{stage}.json").read_text())["items"][-1]
source = get("source")["metadata"]
for value in (source["namespace"], source["name"], source["annotations"]["dbaas.kubeblocks.io/restore-drill"],
              get("restore")["metadata"]["name"], get("backup")["metadata"]["name"],
              get("repo")["metadata"]["name"]):
    print(value)
PY
)
[[ "${#identifiers[@]}" == 6 ]]
ns="${identifiers[0]}"
source="${identifiers[1]}"
run="${identifiers[2]}"
target="${identifiers[3]}"
backup="${identifiers[4]}"
repo="${identifiers[5]}"
db=("${k[@]}" -n "$ns")
src="clusters.apps.kubeblocks.io/$source"
dst="clusters.apps.kubeblocks.io/$target"
bck="backups.dataprotection.kubeblocks.io/$backup"

source_info=$("${db[@]}" get "$src" -o jsonpath='{.metadata.annotations.dbaas\.kubeblocks\.io/restore-drill}{" "}{.spec.backup.repoName}{" "}{.metadata.uid}')
read -r source_run source_repo source_uid <<< "$source_info"
[[ "$source_run" == "$run" && "$source_repo" == "$repo" && -n "$source_uid" ]]
existing=$("${db[@]}" get "$dst" "$bck" --ignore-not-found -o name)
[[ -z "$existing" ]]
"${k[@]}" wait --for=jsonpath='{.status.phase}'=Ready --timeout=5m \
  "backuprepos.dataprotection.kubeblocks.io/$repo"
"${db[@]}" wait --for=jsonpath='{.status.phase}'=Running --timeout=5m "$src"
policy_repo=$("${db[@]}" get "backuppolicies.dataprotection.kubeblocks.io/$source-postgresql-backup-policy" \
  -o jsonpath='{.spec.backupRepoName}')
[[ "$policy_repo" == "$repo" ]]

# Keep credentials inside the database Pod. Read only the expected scalar SQL results.
sql() {
  local instance="$1" name spec
  shift
  spec="app.kubernetes.io/instance=$instance,apps.kubeblocks.io/component-name=postgresql,kubeblocks.io/role=primary"
  name=$("${db[@]}" get pods -l "$spec" -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}')
  [[ -n "$name" && "$name" != *$'\n'* ]] || return 1
  "${db[@]}" exec -i "$name" -c postgresql -- psql -X -w -qAt -v ON_ERROR_STOP=1 \
    -v "run_id=$run" -h 127.0.0.1 -d postgres "$@"
}

sql_path=deploy/operations/postgresql
before=$(sql "$source" -v stage=before < "$sql_path/marker-write.sql")
[[ "$before" =~ ^[0-9]+$ ]]
"${db[@]}" create -f "$work/backup.json"
"${db[@]}" wait --for=jsonpath='{.status.phase}'=Completed --timeout=20m "$bck"
"${db[@]}" get "$bck" \
  -o jsonpath='{.metadata.uid}{" "}{.status.phase}{" "}{.status.startTimestamp}{" "}{.status.completionTimestamp}{"\n"}' \
  > "$work/backup-evidence.txt"

after=$(sql "$source" -v stage=after < "$sql_path/marker-write.sql")
[[ "$after" =~ ^[0-9]+$ && "$after" -ge "$before" ]]
[[ "$(sql "$source" < "$sql_path/marker-check.sql")" == '1|1' ]]
restore_start=$(date -u +%s)
"${db[@]}" create -f "$work/restore.json"
"${db[@]}" wait --for=jsonpath='{.status.phase}'=Running --timeout=20m "$dst"
target_info=$("${db[@]}" get "$dst" -o jsonpath='{.metadata.uid}{" "}{.metadata.generation}{" "}{.status.observedGeneration}')
read -r target_uid generation observed <<< "$target_info"
[[ -n "$target_uid" && "$target_uid" != "$source_uid" && -n "$observed" && "$generation" == "$observed" ]]
restore_rows=$("${db[@]}" get restores.dataprotection.kubeblocks.io \
  -l "app.kubernetes.io/instance=$target" -o jsonpath='{range .items[*]}{.spec.backup.name}{" "}{.status.phase}{"\n"}{end}')
[[ -n "$restore_rows" ]]
while read -r restore_backup phase; do
  [[ "$restore_backup" == "$backup" && "$phase" == Completed ]]
done <<< "$restore_rows"
result=$(sql "$target" < "$sql_path/marker-check.sql")
[[ "$result" == '1|0' ]]
restore_end=$(date -u +%s)
printf 'verified_utc=%s\nsource_uid=%s\nrestore_uid=%s\nmarker_counts=%s\nrpo_drill_seconds=%s\nrto_seconds=%s\n' \
  "$(date -u +%FT%TZ)" "$source_uid" "$target_uid" "$result" "$((after-before))" "$((restore_end-restore_start))" \
  > "$work/result.txt"
cat "$work/result.txt"
