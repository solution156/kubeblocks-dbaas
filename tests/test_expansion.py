from io import BytesIO
import json
import subprocess
import unittest
from wsgiref.util import setup_testing_defaults

from dbaas import gitops, mysql_ops
from test_gitops import CATALOG, fixture
from test_portal import HEAD, sample

MYSQL_REQUEST = {"project": "team-a", "instance": "alt-db", "offering": "mysql-dev@1"}
MYSQL_DRILL = {
    "source": "mysql-source", "restore": "mysql-restored", "backup": "mysql-drill-backup",
    "backupRepo": "fixture-backuprepo", "registry": "registry.fixture.invalid/mirror",
    "pullSecret": "mirror-pull", "sourceCredentialSecret": "source-login",
    "restoreCredentialSecret": "restore-login",
}


def mysql_environment():
    config = fixture()
    config["projects"]["team-a"]["offerings"] = ["postgres-dev@1", "mysql-dev@1"]
    return gitops.environment(config)


class ExpansionTests(unittest.TestCase):
    def test_engine_opt_in_and_namespace_scoped_port(self):
        with self.assertRaises(gitops.Invalid):
            gitops.bundle(MYSQL_REQUEST, "team-a", fixture(), CATALOG)
        config = mysql_environment()
        bundle = gitops.bundle(MYSQL_REQUEST, "team-a", config, CATALOG)
        cluster = json.loads(bundle["desired/alt-db/cluster.json"])
        component = cluster["spec"]["componentSpecs"][0]
        self.assertEqual(component["componentDef"], "mysql-8.4-1.0.2")
        self.assertEqual(component["serviceVersion"], "8.4.7")
        self.assertEqual(cluster["metadata"]["namespace"], "db-a")
        policy = json.loads(bundle["desired/alt-db/network-policy.json"])
        self.assertEqual(policy["spec"]["ingress"][1]["ports"], [{"port": 3306, "protocol": "TCP"}])
        with self.assertRaises(gitops.Invalid):
            gitops.bundle(dict(MYSQL_REQUEST, project="team-b"), "team-b", config, CATALOG)

    def test_mysql_probe_and_physical_backup_are_separate(self):
        objects = mysql_ops.drill(MYSQL_DRILL, "team-a", mysql_environment(), CATALOG)
        source = objects["source"][-1]
        backup = objects["backup"][0]
        target = objects["restore"][-1]
        self.assertEqual(source["spec"]["backup"]["method"], "xtrabackup")
        self.assertEqual(source["spec"]["componentSpecs"], target["spec"]["componentSpecs"])
        annotations = target["metadata"]["annotations"]
        self.assertEqual(json.loads(annotations["kubeblocks.io/restore-from-backup"])["mysql"]["name"],
                         backup["metadata"]["name"])
        self.assertNotEqual(source["metadata"]["name"], target["metadata"]["name"])
        probe = objects["probe-restore"][0]
        self.assertEqual(probe["metadata"]["namespace"], "app-a")
        client = probe["spec"]["template"]["spec"]["containers"][0]
        self.assertIn("mysql-restored-mysql.db-a.svc.cluster.local", json.dumps(client["env"]))
        self.assertNotIn("source-login", json.dumps(client["env"]))
        for output, expected in [("8.4.7\\n1\\n", 0), ("8.4.6\\n1\\n", 1), ("8.4.7\\n0\\n", 1)]:
            shell, flags, command = client["command"]
            result = subprocess.run([shell, flags, f'mysql() {{ printf "{output}"; }}\n{command}'],
                                    capture_output=True, text=True)
            self.assertEqual((result.returncode, result.stdout), (expected, "1\n" if expected == 0 else ""))



class AutomationTests(unittest.TestCase):
    TOKEN_A = "a" * 48
    TOKEN_B = "b" * 48
    COLLECTION = "/api/v1/projects/team-a/requests"
    ITEM = COLLECTION + "/demo"

    def setUp(self):
        self.portal, self.gitlab, _ = sample()
        self.portal.automation = {"team-a": self.TOKEN_A, "team-b": self.TOKEN_B}

    def call(self, path, token, body=None):
        env = {}
        setup_testing_defaults(env)
        env.update(PATH_INFO=path, HTTP_AUTHORIZATION=f"Bearer {token}")
        if body is not None:
            data = json.dumps(body).encode()
            env.update(REQUEST_METHOD="POST", CONTENT_TYPE="application/json",
                       CONTENT_LENGTH=str(len(data)), **{"wsgi.input": BytesIO(data)})
        metadata = []
        result = self.portal(env, lambda status, headers: metadata.extend((status, dict(headers))))
        return (metadata[0], json.loads(b"".join(result)), metadata[1])

    def test_api_scope_and_schema(self):
        body = {"instance": "demo", "offering": "postgres-dev@1"}
        self.assertEqual(self.call(self.COLLECTION, self.TOKEN_B, body)[0], "403 Forbidden")
        self.assertEqual(self.call(self.ITEM, "wrong")[0], "403 Forbidden")
        self.assertEqual(self.call(self.COLLECTION, self.TOKEN_A, dict(body, project="team-b"))[0],
                         "400 Bad Request")
        self.assertEqual(self.gitlab.commits, 0)

    def test_api_retry_and_operation_lifecycle(self):
        body = {"instance": "demo", "offering": "postgres-dev@1"}
        for _ in range(2):
            status, data, headers = self.call(self.COLLECTION, self.TOKEN_A, body)
            self.assertEqual(status, "202 Accepted")
            self.assertEqual(headers["Location"], self.ITEM)
            self.assertEqual(data["mergeRequest"], 7)
        self.assertEqual((self.gitlab.commits, len(self.gitlab.mrs)), (1, 1))
        self.assertEqual(self.call(self.ITEM, self.TOKEN_A)[1]["state"], "pending_review")
        self.gitlab.mrs[0]["state"] = "closed"
        self.assertEqual(self.call(self.ITEM, self.TOKEN_A)[1]["state"], "rejected")
        self.gitlab.branches["main"] = HEAD
        status, data, _ = self.call(self.ITEM, self.TOKEN_A)
        self.assertEqual((status, data["state"], data["sync"]), ("200 OK", "ready", "Synced"))
        self.assertEqual(self.call(self.COLLECTION, self.TOKEN_A, body)[0], "200 OK")
        self.assertEqual(self.gitlab.commits, 1)
