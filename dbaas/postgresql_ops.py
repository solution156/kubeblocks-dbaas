"""PostgreSQL v1.0.2 physical backup and restore drills."""
import argparse
import re

from dbaas import gitops
from dbaas.postgresql import COMPONENT

DP = "dataprotection.kubeblocks.io/v1alpha1"
DRILL_METHOD = "pg-basebackup"


def drill_objects(settings, project, config, catalog):
    gitops.fields(settings, ("source", "restore", "run", "backupRepo", "backupStorageClass", "backupCapacity"))
    source, target = [gitops.slug(settings[key], 32) for key in ("source", "restore")]
    run = gitops.slug(settings["run"], 24)
    if source == target:
        raise gitops.Invalid("restore requires a distinct instance")
    repo = gitops.slug(settings["backupRepo"])
    storage_class = settings["backupStorageClass"]
    gitops.dns_name(storage_class)
    if storage_class == config["projects"][project]["storageClass"]:
        raise gitops.Invalid("use the dedicated backup storage class")
    capacity = settings["backupCapacity"]
    if not isinstance(capacity, str) or not re.fullmatch(r"[1-9][0-9]*(Gi|Ti)", capacity):
        raise gitops.Invalid("backup capacity must be a positive Gi or Ti quantity")
    namespace = config["projects"][project]["databaseNamespace"]
    backup_name = f"{source}-{run}"
    policy_name = f"{source}-{COMPONENT}-backup-policy"
    backup_repo = {
        "apiVersion": DP, "kind": "BackupRepo", "metadata": {"name": repo},
        "spec": {"storageProviderRef": "pvc", "accessMethod": "Mount",
                 "volumeCapacity": capacity, "pvReclaimPolicy": "Retain",
                 "pathPrefix": run, "config": {"storageClassName": storage_class,
                                               "accessMode": "ReadWriteMany", "volumeMode": "Filesystem"}},
    }

    def instance(name):
        request = {"project": project, "instance": name, "offering": "postgres-dev@1"}
        bundle = gitops.bundle(request, project, config, catalog)
        return [gitops.decode(bundle[f"desired/{name}/{file}.json"])
                for file in ("network-policy", "cluster")]

    source_objects = instance(source)
    source_objects[0]["spec"]["ingress"].append({
        "from": [{"podSelector": {"matchLabels": {
            "dataprotection.kubeblocks.io/backup-policy": policy_name,
        }}}],
        "ports": [{"protocol": "TCP", "port": 5432}],
    })
    source_objects[-1]["metadata"]["annotations"] = {"dbaas.kubeblocks.io/restore-drill": run}
    # The explicit repository is also used by the generated BackupPolicy. Keep
    # the schedule disabled for the drill so that the timed backup is on demand.
    source_objects[-1]["spec"]["backup"] = {
        "enabled": False, "method": DRILL_METHOD, "repoName": repo, "pitrEnabled": False,
    }
    backup = gitops.manifest(DP, "Backup", backup_name, namespace, {
        "backupPolicyName": policy_name,
        "backupMethod": DRILL_METHOD, "deletionPolicy": "Retain",
    })
    restore_objects = instance(target)
    restore_objects[-1]["metadata"]["annotations"] = {
        "kubeblocks.io/restore-from-backup": gitops.encode({
            COMPONENT: {"name": backup_name, "namespace": namespace, "volumeRestorePolicy": "Parallel"},
        }).strip(),
    }
    return {"repo": [backup_repo], "source": source_objects, "backup": [backup], "restore": restore_objects}


def monitoring(config, project, monitor):
    gitops.fields(monitor, ("namespace", "collectorPodLabels", "discoveryLabels"))
    collector = gitops.slug(monitor["namespace"])
    location = config["projects"][project]
    db_ns = location["databaseNamespace"]
    if collector in {scope[key] for scope in config["projects"].values()
                     for key in ("databaseNamespace", "clientNamespace")}:
        raise gitops.Invalid("monitoring namespace must be dedicated")
    for key in ("collectorPodLabels", "discoveryLabels"):
        labels = monitor[key]
        if not isinstance(labels, dict) or not labels or any(not isinstance(v, str) or not v for v in labels.values()):
            raise gitops.Invalid("set monitoring selection labels")
    selector = {"matchLabels": {"apps.kubeblocks.io/component-name": COMPONENT,
                                "app.kubernetes.io/managed-by": "kubeblocks"}}
    name = f"dbaas-{project}-postgresql"
    policy = gitops.manifest("networking.k8s.io/v1", "NetworkPolicy", name, db_ns, {
        "podSelector": selector, "policyTypes": ["Ingress"],
        "ingress": [{"from": [{
            "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": collector}},
            "podSelector": {"matchLabels": monitor["collectorPodLabels"]},
        }], "ports": [{"protocol": "TCP", "port": 9187}]}],
    })
    labels = monitor["discoveryLabels"]
    pod_monitor = gitops.manifest("monitoring.coreos.com/v1", "PodMonitor", name, collector, {
        "selector": selector, "namespaceSelector": {"matchNames": [db_ns]},
        "podMetricsEndpoints": [{"port": "http-metrics", "path": "/metrics", "interval": "30s",
                                 "relabelings": [{"targetLabel": "dbaas_project", "replacement": project}]}],
    }, labels)
    match = f'{{dbaas_project="{project}"}}'
    alerts = gitops.manifest("monitoring.coreos.com/v1", "PrometheusRule", name, collector, {
        "groups": [{"name": name, "rules": [
            {"alert": "DBaaSPostgreSQLScrapeDown",
             "expr": f"up{match} == 0 or absent(up{match})", "for": "5m",
             "labels": {"severity": "warning", "dbaas_project": project},
             "annotations": {"summary": "Không scrape được PostgreSQL exporter của project"}},
            {"alert": "DBaaSPostgreSQLUnavailable", "expr": f"pg_up{match} == 0", "for": "5m",
             "labels": {"severity": "critical", "dbaas_project": project},
             "annotations": {"summary": "PostgreSQL exporter không kết nối được database"}},
        ]}],
    }, labels)
    return [policy, pod_monitor, alerts]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--environment", required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--settings", required=True)
    parser.add_argument("stage", choices=("repo", "source", "backup", "restore", "monitoring"))
    args = parser.parse_args()
    try:
        config = gitops.environment(gitops.load(args.environment))
        settings = gitops.load(args.settings)
        if args.stage == "monitoring":
            items = monitoring(config, args.project, settings)
        else:
            items = drill_objects(settings, args.project, config, gitops.load(gitops.CATALOG))[args.stage]
        print(gitops.encode({"apiVersion": "v1", "kind": "List", "items": items}), end="")
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Invalid operation settings ({type(error).__name__})\n")


if __name__ == "__main__":
    main()
