"""Read GitLab and Kubernetes state within a configured project."""
import json
import re
import ssl
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import HTTPSHandler, HTTPRedirectHandler, Request, build_opener

from dbaas import gitops


class UpstreamError(Exception):
    def __init__(self, status=503):
        self.status = status
        super().__init__("upstream request failed")


class Conflict(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, url):
        return None


class HTTPS:
    def __init__(self, origin, ca=None):
        self.origin = origin
        self.opener = build_opener(NoRedirect(), HTTPSHandler(context=ssl.create_default_context(cafile=ca)))

    def request(self, method, path, headers, values=None, raw=False):
        body = None if values is None else json.dumps(values).encode()
        request = Request(self.origin + path, data=body, headers=headers, method=method)
        if body is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with self.opener.open(request, timeout=6) as response:
                result = response.read(8 * 1024 * 1024 + 1)
            if len(result) > 8 * 1024 * 1024:
                raise UpstreamError()
            return result.decode() if raw else json.loads(result)
        except HTTPError as error:
            raise UpstreamError(error.code) from None
        except (OSError, URLError, ValueError):
            raise UpstreamError() from None


def optional(call, *args):
    try:
        return call(*args)
    except UpstreamError as error:
        if error.status == 404:
            return None
        raise


class GitLab:
    def __init__(self, transport, repository_id, token):
        self.transport = transport
        self.repository_id = repository_id
        self.path = f"/api/v4/projects/{repository_id}"
        self.headers = {"PRIVATE-TOKEN": token}

    def get(self, route, raw=False, **query):
        suffix = f"?{urlencode(query)}" if query else ""
        return self.transport.request("GET", self.path + route + suffix, self.headers, raw=raw)

    def post(self, path, data):
        return self.transport.request("POST", self.path + path, self.headers, data)

    def pages(self, route, **query):
        for page in range(1, 21):
            result = self.get(route, page=page, per_page=100, **query)
            if not isinstance(result, list):
                raise UpstreamError()
            yield from result
            if len(result) < 100:
                return
        raise UpstreamError()

    def file(self, path, revision):
        return self.get(f"/repository/files/{quote(path, safe='')}/raw", raw=True, ref=revision)

    def branch_revision(self, name):
        branch = self.get(f"/repository/branches/{quote(name, safe='')}")
        revision = branch["commit"]["id"]
        if not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise UpstreamError()
        return revision

    def existing(self, request, revision):
        saved = optional(self.file, f'requests/{request["instance"]}.json', revision)
        if saved is None:
            return False
        if saved != gitops.encode(request):
            raise Conflict()
        return True

    def matching_mr(self, branch, state="opened"):
        matches = self.get("/merge_requests", state=state, source_branch=branch, target_branch="main",
                           order_by="updated_at", sort="desc", per_page=100)
        if not isinstance(matches, list) or any(not isinstance(match, dict) for match in matches):
            raise UpstreamError()
        matches = [match for match in matches if match.get("source_project_id") == self.repository_id]
        if not matches:
            return None
        iid = matches[0]["iid"]
        if type(iid) is not int or iid <= 0:
            raise UpstreamError()
        return iid

    def submit(self, request, bundle, actor):
        name = request["instance"]
        branch = f"dbaas-{name}"
        main = self.branch_revision("main")
        if self.existing(request, main):
            return None
        revision = optional(self.branch_revision, branch)
        if revision is None:
            try:
                self.post("/repository/commits", {
                    "branch": branch,
                    "start_sha": main,
                    "commit_message": f"Request database {name}",
                    "actions": [{"action": "create", "file_path": path, "content": payload}
                                for path, payload in sorted(bundle.items())],
                })
            except UpstreamError as error:
                if error.status not in {400, 409}:
                    raise
            revision = optional(self.branch_revision, branch)
            if revision is None:
                if self.existing(request, self.branch_revision("main")):
                    return None
                raise UpstreamError()
        if any(optional(self.file, path, revision) != payload for path, payload in bundle.items()):
            raise Conflict()
        iid = self.matching_mr(branch)
        if iid is not None:
            return iid
        try:
            result = self.post("/merge_requests", {
                "source_branch": branch,
                "target_branch": "main",
                "title": f"Provision {name}",
                "description": f"Requested through DBaaS by {actor}.",
                "remove_source_branch": True,
            })
            return result["iid"]
        except UpstreamError as error:
            if error.status not in {400, 409}:
                raise
            iid = self.matching_mr(branch)
            if iid is None and not self.existing(request, self.branch_revision("main")):
                raise
            return iid

    def instances(self, project, catalog, main):
        try:
            entries = list(self.pages("/repository/tree", path="requests", ref=main))
        except UpstreamError as error:
            if error.status == 404:
                return
            raise
        for entry in entries:
            name = entry["name"]
            if name == ".gitkeep" and entry["type"] == "blob":
                continue
            if entry["type"] != "blob" or not name.endswith(".json"):
                raise UpstreamError()
            slug = gitops.slug(name.removesuffix(".json"), 32)
            request = gitops.decode(self.file(f"requests/{name}", main))
            gitops.validate_request(request, project, catalog)
            if request["instance"] != slug:
                raise UpstreamError()
            yield request


class Kubernetes:
    def __init__(self, transport, token_file):
        self.transport = transport
        self.token_file = token_file

    def get(self, path):
        token = self.token_file.read_text().strip()
        return self.transport.request("GET", path, {"Authorization": f"Bearer {token}"})

    def state(self, namespace, argo_namespace, project):
        app = optional(self.get, f"/apis/argoproj.io/v1alpha1/namespaces/{argo_namespace}/applications/dbaas-{project}")
        clusters = {}
        path = f"/apis/apps.kubeblocks.io/v1/namespaces/{namespace}/clusters"
        query = {"labelSelector": f"dbaas.kubeblocks.io/project={project}", "limit": 100}
        for _ in range(20):
            response = self.get(f"{path}?{urlencode(query)}")
            for item in response["items"]:
                clusters[item["metadata"]["name"]] = item
            cursor = response.get("metadata", {}).get("continue")
            if not cursor:
                return app, clusters
            query["continue"] = cursor
        raise UpstreamError()
