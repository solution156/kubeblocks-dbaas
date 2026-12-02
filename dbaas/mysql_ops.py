"""Render distinct MySQL 8.4.7 smoke and backup/restore resources."""
import argparse
import re

from dbaas import gitops, mysql

DP = "dataprotection.kubeblocks.io/v1alpha1"
IMAGE_DIGEST = "b306273d4d36bc1a7f265130c3dd93c0462253af7634203e569add0403a7b273"


def drill(settings, project, config, catalog):
    gitops.fields(settings, ("source", "restore", "backup", "backupRepo", "registry", "pullSecret",
                             "sourceCredentialSecret", "restoreCredentialSecret"))
    source, restore, backup = (gitops.slug(settings[key], 32) for key in ("source", "restore", "backup"))
    if source == restore:
        raise gitops.Invalid("restore requires a distinct MySQL instance")
    repo, pull = (gitops.slug(settings[key]) for key in ("backupRepo", "pullSecret"))
    registry = settings["registry"]
    if not isinstance(registry, str) or not re.fullmatch(
        r"[a-z0-9.-]+(?::[0-9]+)?/[a-z0-9][a-z0-9._-]*", registry
    ):
        raise gitops.Invalid("expected a trusted internal registry prefix")
    location = config["projects"][project]
    namespace = location["databaseNamespace"]
    policy_name = f"{source}-mysql-backup-policy"

    def objects(name):
        request = {"instance": name, "project": project, "offering": "mysql-dev@1"}
        files = gitops.bundle(request, project, config, catalog)
        return [gitops.decode(files[f"desired/{name}/{kind}.json"]) for kind in ("network-policy", "cluster")]

    source_objects = objects(source)
    source_objects[0]["spec"]["ingress"].append({
        "from": [{"podSelector": {"matchLabels": {"dataprotection.kubeblocks.io/backup-policy": policy_name}}}],
        "ports": [{"protocol": "TCP", "port": mysql.PORT}],
    })
    source_objects[-1]["spec"]["backup"] = {
        "enabled": False, "method": "xtrabackup", "repoName": repo, "pitrEnabled": False,
    }
    backup_object = gitops.manifest(DP, "Backup", backup, namespace, {
        "backupPolicyName": policy_name, "backupMethod": "xtrabackup", "deletionPolicy": "Retain",
    })
    restore_objects = objects(restore)
    restore_objects[-1]["metadata"]["annotations"] = {
        "kubeblocks.io/restore-from-backup": gitops.encode({
            "mysql": {"name": backup, "namespace": namespace, "volumeRestorePolicy": "Parallel"},
        }).strip(),
    }

    def smoke(name, credential):
        gitops.slug(credential)
        host = mysql.endpoint(name, namespace, config["clusterDomain"])
        command = [
            "/bin/sh", "-ec",
            """result="$(mysql --batch --skip-column-names --connect-timeout=10 --ssl-mode=REQUIRED \
              --host="$DB_HOST" --user="$DB_USER" \
              --execute="SELECT SUBSTRING_INDEX(VERSION(), '-', 1); SELECT 1")"
[ "$result" = "$(printf '8.4.7\n1')" ]
printf '1\n'
""",
        ]
        return gitops.manifest("batch/v1", "Job", f"{name}-sql-smoke", location["clientNamespace"], {
            "backoffLimit": 0, "activeDeadlineSeconds": 120,
            "template": {"spec": {
                "automountServiceAccountToken": False, "restartPolicy": "Never",
                "imagePullSecrets": [{"name": pull}],
                "containers": [{
                    "name": "mysql-client", "image": f"{registry}/apecloud/mysql@sha256:{IMAGE_DIGEST}",
                    "imagePullPolicy": "Always", "command": command,
                    "env": [{"name": "DB_HOST", "value": host}, *[
                        {"name": env, "valueFrom": {"secretKeyRef": {"name": credential, "key": key}}}
                        for env, key in (("DB_USER", "username"), ("MYSQL_PWD", "password"))
                    ]],
                    "securityContext": {"runAsNonRoot": True, "runAsUser": 65532,
                                        "allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}},
                }],
            }},
        })

    return {"source": source_objects, "backup": [backup_object], "restore": restore_objects,
            "probe-source": [smoke(source, settings["sourceCredentialSecret"])],
            "probe-restore": [smoke(restore, settings["restoreCredentialSecret"])]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--environment", required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--settings", required=True)
    parser.add_argument("stage", choices=("source", "backup", "restore", "probe-source", "probe-restore"))
    args = parser.parse_args()
    try:
        config = gitops.environment(gitops.load(args.environment))
        items = drill(gitops.load(args.settings), args.project, config, gitops.load(gitops.CATALOG))[args.stage]
        print(gitops.encode({"apiVersion": "v1", "kind": "List", "items": items}), end="")
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Invalid MySQL settings ({type(error).__name__})\n")


if __name__ == "__main__":
    main()
