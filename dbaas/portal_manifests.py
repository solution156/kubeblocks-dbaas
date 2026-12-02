"""Render the portal workload and narrowly scoped observer RBAC."""
import argparse
import re

from dbaas import gitops


def metadata(name, namespace):
    return {"name": name, "namespace": namespace}


def object_(api, kind, name, namespace, **body):
    return {"apiVersion": api, "kind": kind, "metadata": metadata(name, namespace), **body}


def access(namespace, role, rules, portal_ns):
    api = "rbac.authorization.k8s.io/v1"
    group = "rbac.authorization.k8s.io"
    yield object_(api, "Role", role, namespace, rules=rules)
    yield object_(api, "RoleBinding", role, namespace, roleRef={
        "apiGroup": group, "kind": "Role", "name": role,
    }, subjects=[{"kind": "ServiceAccount", "name": "dbaas-portal", "namespace": portal_ns}])


def manifests(environment, workload):
    gitops.fields(workload, ("namespace", "image", "configMap", "credentialsSecret", "pullSecret",
                             "proxyNamespace", "proxyPodLabels"))
    ns, proxy_ns = (gitops.slug(workload[key]) for key in ("namespace", "proxyNamespace"))
    image = workload["image"]
    if not isinstance(image, str) or not re.fullmatch(
        r"[a-z0-9.-]+(?::[0-9]+)?/[a-z0-9_./-]+@sha256:[0-9a-f]{64}", image
    ):
        raise gitops.Invalid("expected an internal portal image by digest")
    labels = workload["proxyPodLabels"]
    if not isinstance(labels, dict) or not labels or any(
        not isinstance(key, str) or not isinstance(value, str) or not value for key, value in labels.items()
    ):
        raise gitops.Invalid("dedicated proxy Pod labels are required")
    if ns == proxy_ns or ns == environment["argoNamespace"] or any(
        ns in (project["clientNamespace"], project["databaseNamespace"])
        for project in environment["projects"].values()
    ):
        raise gitops.Invalid("portal requires a dedicated namespace")
    name = "dbaas-portal"
    app_labels = {"app.kubernetes.io/name": name}
    config_map, creds, pull = (gitops.slug(workload[key]) for key in ("configMap", "credentialsSecret", "pullSecret"))
    yield object_("v1", "ServiceAccount", name, ns)
    yield object_("apps/v1", "Deployment", name, ns, spec={
        "replicas": 1, "selector": {"matchLabels": app_labels},
        "template": {"metadata": {"labels": app_labels}, "spec": {
            "serviceAccountName": name, "imagePullSecrets": [{"name": pull}],
            "securityContext": {"runAsNonRoot": True, "seccompProfile": {"type": "RuntimeDefault"}},
            "containers": [{
                "name": "portal", "image": image, "ports": [{"name": "http", "containerPort": 8080}],
                "env": [
                    {"name": "DBAAS_PORTAL_CONFIG", "value": "/config/settings.json"},
                    {"name": "DBAAS_ENVIRONMENT", "value": "/config/environment.json"},
                ],
                "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                    "capabilities": {"drop": ["ALL"]}},
                "volumeMounts": [
                    {"name": "config", "mountPath": "/config", "readOnly": True},
                    {"name": "credentials", "mountPath": "/credentials", "readOnly": True},
                    {"name": "tmp", "mountPath": "/tmp"},
                ],
                "readinessProbe": {"httpGet": {"path": "/healthz", "port": "http"}},
                "livenessProbe": {"httpGet": {"path": "/healthz", "port": "http"}},
            }],
            "volumes": [{"name": "config", "configMap": {"name": config_map}},
                        {"name": "credentials", "secret": {"secretName": creds}},
                        {"name": "tmp", "emptyDir": {"sizeLimit": "32Mi"}}],
        }},
    })
    yield object_("v1", "Service", name, ns, spec={
        "selector": app_labels, "ports": [{"port": 8080, "targetPort": "http"}],
    })
    yield object_("networking.k8s.io/v1", "NetworkPolicy", name, ns, spec={
        "podSelector": {"matchLabels": app_labels}, "policyTypes": ["Ingress"],
        "ingress": [{"from": [{
            "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": proxy_ns}},
            "podSelector": {"matchLabels": labels},
        }], "ports": [{"protocol": "TCP", "port": 8080}]}],
    })
    yield from access(environment["argoNamespace"], "dbaas-portal-sync", [{
        "apiGroups": ["argoproj.io"], "resources": ["applications"], "verbs": ["get"],
        "resourceNames": [f"dbaas-{project}" for project in sorted(environment["projects"])],
    }], ns)
    for project in environment["projects"].values():
        yield from access(project["databaseNamespace"], "dbaas-portal-ready", [{
            "apiGroups": ["apps.kubeblocks.io"], "resources": ["clusters"], "verbs": ["list"],
        }], ns)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--environment", required=True)
    parser.add_argument("--workload", required=True)
    args = parser.parse_args()
    try:
        items = list(manifests(gitops.environment(gitops.load(args.environment)), gitops.load(args.workload)))
        print(gitops.encode({"apiVersion": "v1", "kind": "List", "items": items}), end="")
    except (OSError, ValueError) as error:
        parser.exit(1, f"Portal configuration invalid ({type(error).__name__})\n")
