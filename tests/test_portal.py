from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlencode, urlsplit
import unittest
from wsgiref.util import setup_testing_defaults

from dbaas import gitops, portal
from dbaas.portal_clients import Conflict, GitLab, UpstreamError
from dbaas.portal_manifests import manifests
from test_gitops import CATALOG, REQUEST, fixture

BASE = "1" * 40
HEAD = "2" * 40
KEY = "test-proxy-key-" + "x" * 35


class GitLabFixture:
    def __init__(self):
        self.branches = {"main": BASE}
        self.files = {BASE: {}}
        self.commits = 0
        self.mrs = []
        self.race = False

    def request(self, method, path, headers, values=None, raw=False):
        url = urlsplit(path)
        route = url.path.removeprefix("/api/v4/projects/1")
        if method == "POST" and route == "/repository/commits":
            self.commits += 1
            self.branches[values["branch"]] = HEAD
            self.files[HEAD] = {a["file_path"]: a["content"] for a in values["actions"]}
            if self.race:
                raise UpstreamError(400)
            return {"id": HEAD}
        if route.startswith("/repository/branches/"):
            branch = route.rsplit("/", 1)[1]
            if branch not in self.branches:
                raise UpstreamError(404)
            return {"commit": {"id": self.branches[branch]}}
        if route.startswith("/repository/files/") and raw:
            file = unquote(route.split("/")[3])
            revision = parse_qs(url.query)["ref"][0]
            if file not in self.files[revision]:
                raise UpstreamError(404)
            return self.files[revision][file]
        if route == "/repository/tree":
            revision = parse_qs(url.query)["ref"][0]
            return [{"name": Path(file).name, "type": "blob"} for file in self.files[revision]
                    if file.startswith("requests/")]
        if route == "/merge_requests":
            if method == "GET":
                filters = parse_qs(url.query)
                return [mr for mr in self.mrs if mr.get("state", "opened") in filters.get("state", ["opened"])
                        and mr["source_branch"] in filters.get("source_branch", [mr["source_branch"]])]
            self.mrs.append({"iid": 7, "source_branch": values["source_branch"], "source_project_id": 1})
            return self.mrs[0]
        raise AssertionError((method, path))


class KubernetesFixture:
    def state(self, namespace, argo, project):
        assert (namespace, argo, project) == ("db-a", "gitops", "team-a")
        now = datetime.now(timezone.utc)
        return {"status": {"sync": {"status": "Synced", "revision": HEAD}, "reconciledAt": now.isoformat()}}, {
            "demo": {"metadata": {"generation": 1},
                     "status": {"observedGeneration": 1, "phase": "Running"}},
        }


def sample():
    transport_a = GitLabFixture()
    transport_b = GitLabFixture()
    settings = {
        "publicOrigin": "https://portal.fixture.invalid",
        "projects": {"team-a": {"group": "teams/a"}, "team-b": {"group": "teams/b"}},
    }
    app = portal.Portal(fixture(), CATALOG, settings, {
        "team-a": GitLab(transport_a, 1, "fixture-token"),
        "team-b": GitLab(transport_b, 2, "fixture-token"),
    }, KubernetesFixture(), KEY)
    return app, transport_a, transport_b


class PortalTests(unittest.TestCase):
    def setUp(self):
        self.app, self.gitlab, self.other = sample()

    def call(self, path="/", query="", form=None, trusted=True, origin=None):
        env = {}
        setup_testing_defaults(env)
        env.update(PATH_INFO=path, QUERY_STRING=query)
        if trusted:
            env.update(HTTP_X_DBAAS_PROXY_KEY=KEY, HTTP_X_DBAAS_USER="test-user",
                       HTTP_X_DBAAS_GROUPS="teams/a")
        if form:
            body = urlencode(form).encode()
            env.update(REQUEST_METHOD="POST", CONTENT_TYPE="application/x-www-form-urlencoded",
                       CONTENT_LENGTH=str(len(body)), HTTP_ORIGIN=origin,
                       **{"wsgi.input": BytesIO(body)})
        result = []

        def start(status, headers):
            result.append(status)

        return b"".join(self.app(env, start)).decode(), result[0]

    def test_unauthorized_cross_project_and_csrf(self):
        self.assertEqual(self.call(trusted=False)[1], "403 Forbidden")
        self.assertEqual(self.call(query="project=team-b")[1], "403 Forbidden")
        self.assertEqual(self.call(path="/request", form=REQUEST, origin="https://other.invalid")[1], "403 Forbidden")
        self.assertEqual(self.call(path="/request", form=dict(REQUEST, project="team-b"),
                                   origin="https://portal.fixture.invalid")[1], "403 Forbidden")
        self.assertEqual(self.call(path="/request", form=dict(REQUEST, token="sealed"),
                                   origin="https://portal.fixture.invalid")[1], "400 Bad Request")
        self.assertFalse(self.gitlab.commits or self.other.commits)

    def test_same_request_moves_from_review_to_ready(self):
        for _ in range(2):
            self.assertEqual(self.call(path="/request", form=REQUEST, origin="https://portal.fixture.invalid")[1],
                             "303 See Other")
        self.assertEqual(self.gitlab.commits, 1)
        pending, status = self.call()
        self.assertEqual(status, "200 OK")
        self.assertIn("Chờ duyệt", pending)
        self.assertNotIn("team-b", pending)
        self.gitlab.branches["main"] = HEAD
        panel, status = self.call()
        self.assertEqual(status, "200 OK")
        self.assertIn("Sẵn sàng", panel)
        self.assertIn("demo-postgresql-postgresql.db-a.svc.cluster.local:5432", panel)
        self.assertNotIn("fixture-token", panel)
        self.assertEqual(self.call(path="/request", form=REQUEST, origin="https://portal.fixture.invalid")[1],
                         "303 See Other")
        self.assertEqual((self.gitlab.commits, len(self.gitlab.mrs)), (1, 1))

    def test_commit_race_and_conflict(self):
        self.gitlab.race = True
        client = self.app.clients["team-a"]
        bundle = gitops.bundle(REQUEST, "team-a", fixture(), CATALOG)
        self.assertEqual(client.submit(REQUEST, bundle, "test-user"), 7)
        self.gitlab.files[HEAD]["desired/demo/cluster.json"] = "edited"
        with self.assertRaises(Conflict):
            client.submit(REQUEST, bundle, "test-user")

    def test_sync_and_ready_are_independent_and_stale(self):
        app, clusters = KubernetesFixture().state("db-a", "gitops", "team-a")
        now = datetime.now(timezone.utc)
        self.assertEqual(portal.health(app, clusters["demo"], BASE, now)[1], "Unknown")
        self.assertEqual(portal.health(app, clusters["demo"], HEAD, now + timedelta(minutes=6))[0],
                         "provisioning")
        clusters["demo"]["status"]["phase"] = "Failed"
        self.assertEqual(portal.health(app, clusters["demo"], HEAD, now)[0], "error")

    def test_observer_rbac_excludes_secrets(self):
        resources = list(manifests(fixture(), {
            "namespace": "portal", "image": "registry.fixture.invalid/project/portal@sha256:" + "1" * 64,
            "configMap": "config", "credentialsSecret": "credential-refs", "pullSecret": "pull",
            "proxyNamespace": "gateway", "proxyPodLabels": {"app": "proxy"},
        }))
        roles = [item for item in resources if item["kind"] == "Role"]
        self.assertEqual([role["metadata"]["namespace"] for role in roles], ["gitops", "db-a", "db-b"])
        for role in roles:
            for rule in role["rules"]:
                self.assertEqual(len(rule["resources"]), 1)
                self.assertTrue(set(rule["verbs"]) <= {"get", "list"})
                self.assertNotIn("secrets", rule["resources"])
