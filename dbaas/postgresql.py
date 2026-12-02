"""PostgreSQL addon v1.0.2 contract."""

COMPONENT = "postgresql"
PORT = 5432
VERSION = "17.5.0"


def cluster_spec(offering, storage_class):
    return {
        "terminationPolicy": "DoNotTerminate",
        "clusterDef": "postgresql",
        "topology": "replication",
        "componentSpecs": [{
            "name": COMPONENT,
            "componentDef": "postgresql-17-1.0.2",
            "serviceVersion": VERSION,
            "replicas": 1,
            "resources": {
                "requests": {"cpu": offering["cpuRequest"], "memory": offering["memoryRequest"]},
                "limits": {"cpu": offering["cpuLimit"], "memory": offering["memoryLimit"]},
            },
            "volumeClaimTemplates": [{
                "name": "data",
                "spec": {
                    "storageClassName": storage_class,
                    "accessModes": ["ReadWriteOnce"],
                    "resources": {"requests": {"storage": offering["storage"]}},
                },
            }],
        }],
    }


def endpoint(instance, namespace, domain):
    return f"{instance}-postgresql-postgresql.{namespace}.svc.{domain}"
