"""Compile and verify the same GitOps request for the CLI, CI and portal."""
import argparse
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

from dbaas import mysql, postgresql

CATALOG = Path(__file__).resolve().parents[1] / "catalog" / "offerings.json"
ENGINES = {"postgresql": postgresql, "mysql": mysql}
DEFAULT_OFFERING = "postgres-dev@1"


class Invalid(ValueError):
    pass


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Invalid("duplicate JSON key")
        result[key] = value
    return result


def decode(data):
    return json.loads(data, object_pairs_hook=unique_keys)


def encode(data):
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def load(path):
    return decode(Path(path).read_text(encoding="utf-8"))


def fields(value, expected):
    if not isinstance(value, dict) or value.keys() != set(expected):
        raise Invalid("unexpected or missing fields")


def slug(value, limit=63):
    if not isinstance(value, str) or len(value) > limit or not re.fullmatch(
        r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*", value
    ):
        raise Invalid("invalid DNS label")
    return value


def dns_name(value):
    if not isinstance(value, str) or len(value) > 253:
        raise Invalid("invalid DNS name")
    for part in value.split("."):
        slug(part)


def https_url(value):
    if not isinstance(value, str) or any(c.isspace() for c in value):
        raise Invalid("invalid HTTPS origin or repository URL")
    parsed = urlsplit(value)
    if parsed.scheme != "https" or not parsed.hostname or any(
        (parsed.username, parsed.password, parsed.query, parsed.fragment)
    ):
        raise Invalid("invalid HTTPS origin or repository URL")
    return parsed


def environment(config):
    fields(config, ("argoNamespace", "clusterServer", "clusterDomain", "projects"))
    slug(config["argoNamespace"])
    dns_name(config["clusterDomain"])
    if https_url(config["clusterServer"]).path not in ("", "/"):
        raise Invalid("cluster server must be an HTTPS origin")
    projects = config["projects"]
    if not isinstance(projects, dict) or not projects:
        raise Invalid("configure at least one project")
    namespaces, repositories, ids = set(), set(), set()
    for name, project in projects.items():
        slug(name, 48)
        required = {"databaseNamespace", "clientNamespace", "storageClass", "repoURL", "gitlabID"}
        if not isinstance(project, dict) or not required <= project.keys() <= required | {"offerings", "maxInstances"}:
            raise Invalid("unexpected or missing project fields")
        offered = project.get("offerings", [DEFAULT_OFFERING])
        if (not isinstance(offered, list) or not offered
                or any(not isinstance(item, str) for item in offered) or len(set(offered)) != len(offered)):
            raise Invalid("project offerings must be distinct catalog keys")
        if "maxInstances" in project and (type(project["maxInstances"]) is not int or project["maxInstances"] < 0):
            raise Invalid("project quota must be a non-negative integer")
        dns_name(project["storageClass"])
        for key in ("databaseNamespace", "clientNamespace"):
            namespace = slug(project[key])
            if namespace in namespaces or namespace == config["argoNamespace"]:
                raise Invalid("project namespaces must be distinct")
            namespaces.add(namespace)
        repo = project["repoURL"]
        https_url(repo)
        gitlab_id = project["gitlabID"]
        if repo in repositories or type(gitlab_id) is not int or gitlab_id <= 0 or gitlab_id in ids:
            raise Invalid("each project requires a distinct GitLab repository and numeric ID")
        repositories.add(repo)
        ids.add(gitlab_id)
    return config


def allowed_offerings(config, project, catalog):
    keys = config["projects"][project].get("offerings", [DEFAULT_OFFERING])
    if not set(keys) <= catalog.keys():
        raise Invalid("project offering is outside catalog")
    return {key: catalog[key] for key in keys}


def validate_request(request, project, catalog):
    fields(request, ("project", "instance", "offering"))
    if request["project"] != project:
        raise Invalid("request outside project")
    slug(request["instance"], 32)
    if not isinstance(request["offering"], str) or request["offering"] not in catalog:
        raise Invalid("offering is not in catalog")
    return catalog[request["offering"]]


def manifest(api, kind, name, namespace, spec, labels=None):
    metadata = {"name": name, "namespace": namespace}
    if labels:
        metadata["labels"] = labels
    return {"apiVersion": api, "kind": kind, "metadata": metadata, "spec": spec}


def bundle(request, project, config, catalog):
    offering = validate_request(request, project, allowed_offerings(config, project, catalog))
    engine = ENGINES[offering["engine"]]
    location = config["projects"][project]
    name = request["instance"]
    namespace = location["databaseNamespace"]
    selector = {
        "apps.kubeblocks.io/component-name": engine.COMPONENT,
        "app.kubernetes.io/instance": name,
    }
    cluster = manifest("apps.kubeblocks.io/v1", "Cluster", name, namespace,
                       engine.cluster_spec(offering, location["storageClass"]),
                       {"dbaas.kubeblocks.io/project": project})
    policy = manifest("networking.k8s.io/v1", "NetworkPolicy", f"{name}-database", namespace, {
        "podSelector": {"matchLabels": selector},
        "policyTypes": ["Ingress"],
        "ingress": [
            {"from": [{"podSelector": {"matchLabels": selector}}]},
            {"from": [{"namespaceSelector": {"matchLabels": {
                "kubernetes.io/metadata.name": location["clientNamespace"],
            }}}], "ports": [{"protocol": "TCP", "port": engine.PORT}]},
        ],
    })
    # Install the policy before creating database pods on a new instance.
    policy["metadata"]["annotations"] = {"argocd.argoproj.io/sync-wave": "-1"}
    return {
        f"requests/{name}.json": encode(request),
        f"desired/{name}/cluster.json": encode(cluster),
        f"desired/{name}/network-policy.json": encode(policy),
    }


def argo_resources(config, project):
    location = config["projects"][project]
    namespace = config["argoNamespace"]
    name = f"dbaas-{project}"
    destination = {
        "server": config["clusterServer"], "namespace": location["databaseNamespace"],
    }
    scope = manifest("argoproj.io/v1alpha1", "AppProject", name, namespace, {
        "sourceRepos": [location["repoURL"]],
        "destinations": [destination],
        "clusterResourceWhitelist": [],
        "namespaceResourceWhitelist": [
            {"group": "apps.kubeblocks.io", "kind": "Cluster"},
            {"group": "networking.k8s.io", "kind": "NetworkPolicy"},
        ],
    })
    app = manifest("argoproj.io/v1alpha1", "Application", name, namespace, {
        "project": name,
        "destination": destination,
        "source": {
            "repoURL": location["repoURL"], "targetRevision": "main", "path": "desired",
            "directory": {"recurse": True, "include": "{*/cluster.json,*/network-policy.json}"},
        },
        "syncPolicy": {
            "automated": {"prune": False, "selfHeal": True},
            "syncOptions": ["FailOnSharedResource=true"],
        },
    })
    return scope, app


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def tree(repo, revision):
    files = {}
    for entry in git(repo, "ls-tree", "-rz", "--full-tree", revision).split(b"\0"):
        if entry:
            info, path = entry.split(b"\t", 1)
            mode, kind, oid = info.decode().split()
            files[path.decode()] = (mode, kind, oid)
    return files


def check_mr(repo, base, head, project, config, catalog):
    # Resolve both hashes separately from GitLab metadata or an operator-provided ref.
    base, head = [git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()
                  for ref in (base, head)]
    previous, proposed = tree(repo, base), tree(repo, head)
    if any(proposed.get(path) != entry for path, entry in previous.items()):
        raise Invalid("existing files must be immutable in provisioning MRs")
    added = proposed.keys() - previous.keys()
    if any(not path.startswith(("requests/", "desired/")) for path in added):
        raise Invalid("unexpected path in provisioning MR")
    expected = {}
    for path in sorted(p for p in added if p.startswith("requests/")):
        entry = proposed[path]
        if entry[:2] != ("100644", "blob") or int(git(repo, "cat-file", "-s", entry[2])) > 4096:
            raise Invalid("request must be a small plain JSON file")
        request = decode(git(repo, "cat-file", "blob", entry[2]))
        generated = bundle(request, project, config, catalog)
        if path != f'requests/{request["instance"]}.json' or expected.keys() & generated.keys():
            raise Invalid("request path or instance identity conflict")
        expected.update(generated)
    if not expected or expected.keys() != added:
        raise Invalid("MR must add complete request bundles only")
    limit = config["projects"][project].get("maxInstances")
    if limit is not None:
        active = sum(bool(re.fullmatch(r"requests/[^/]+\.json", path)) for path in proposed)
        if active > limit:
            raise Invalid("project instance quota exceeded")
    for path, content in expected.items():
        entry = proposed[path]
        if entry[:2] != ("100644", "blob") or int(git(repo, "cat-file", "-s", entry[2])) != len(content.encode()):
            raise Invalid("generated file differs")
        if git(repo, "cat-file", "blob", entry[2]) != content.encode():
            raise Invalid("generated file differs")


def write_bundle(repo, generated):
    paths = {repo / name: content for name, content in generated.items()}
    for path, content in paths.items():
        if path.resolve() != path or (path.exists() and path.read_text() != content):
            raise Invalid("path already occupied by a different request")
    for path, content in paths.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            with path.open("x", encoding="utf-8") as stream:
                stream.write(content)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--environment", required=True)
    parser.add_argument("--project", required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    render = commands.add_parser("render")
    render.add_argument("request")
    render.add_argument("repo", type=Path)
    check = commands.add_parser("check-mr")
    check.add_argument("repo", type=Path)
    check.add_argument("base")
    check.add_argument("head")
    check.add_argument("--gitlab-id", required=True, type=int)
    commands.add_parser("argo")
    args = parser.parse_args()
    try:
        config = environment(load(args.environment))
        if args.project not in config["projects"]:
            raise Invalid("unknown project")
        catalog = load(CATALOG)
        if args.command == "render":
            root = args.repo.resolve(strict=True)
            write_bundle(root, bundle(load(args.request), args.project, config, catalog))
        elif args.command == "check-mr":
            if args.gitlab_id != config["projects"][args.project]["gitlabID"]:
                raise Invalid("repository outside project")
            check_mr(args.repo, args.base, args.head, args.project, config, catalog)
            print("request bundles verified")
        else:
            print(encode({"apiVersion": "v1", "kind": "List", "items": argo_resources(config, args.project)}), end="")
    except Invalid as error:
        parser.exit(1, f"GitOps validation failed: {error}\n")
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"GitOps validation failed ({type(error).__name__})\n")


if __name__ == "__main__":
    main()
