"""MySQL addon v1.0.2 pilot contract."""
COMPONENT = "mysql"
PORT = 3306
VERSION = "8.4.7"
COMPONENT_DEF = "mysql-8.4-1.0.2"


def cluster_spec(offering, storage_class):
    return {
        "terminationPolicy": "DoNotTerminate",
        "componentSpecs": [{
            "name": COMPONENT,
            "componentDef": COMPONENT_DEF,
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
    return f"{instance}-mysql.{namespace}.svc.{domain}"
