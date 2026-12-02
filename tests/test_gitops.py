from copy import deepcopy
from pathlib import Path
import subprocess
import tempfile
import unittest

from dbaas import gitops

CATALOG = gitops.load(gitops.CATALOG)
REQUEST = {"project": "team-a", "instance": "demo", "offering": "postgres-dev@1"}


def fixture():
    return gitops.environment({
        "argoNamespace": "gitops", "clusterServer": "https://api.fixture.invalid",
        "clusterDomain": "cluster.local",
        "projects": {
            f"team-{letter}": {
                "databaseNamespace": f"db-{letter}", "clientNamespace": f"app-{letter}",
                "storageClass": "fixture-rwo", "gitlabID": index,
                "repoURL": f"https://git.fixture.invalid/teams/{letter}.git",
            } for index, letter in enumerate(("a", "b"), 1)
        },
    })


class GitOpsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.config = fixture()
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("commit", "--allow-empty", "-qm", "seed")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.generated = gitops.bundle(REQUEST, "team-a", self.config, CATALOG)

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args], text=True)

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "change")

    def check(self):
        gitops.check_mr(self.repo, self.base, "HEAD", "team-a", self.config, CATALOG)

    def test_repeat_and_immutability(self):
        gitops.write_bundle(self.repo, self.generated)
        gitops.write_bundle(self.repo, self.generated)
        self.commit()
        self.check()
        self.assertEqual(len(list((self.repo / "desired").glob("*/cluster.json"))), 1)
        self.base = self.git("rev-parse", "HEAD").strip()
        (self.repo / "requests/demo.json").write_text("{}")
        self.commit()
        with self.assertRaises(gitops.Invalid):
            self.check()

    def test_scope_validation_and_secret_fields(self):
        bad = [
            dict(REQUEST, project="team-b"), dict(REQUEST, password="redacted"),
            dict(REQUEST, instance="../team-b"), dict(REQUEST, offering="postgres-dev@2"),
        ]
        for request in bad:
            with self.subTest(request=request), self.assertRaises(gitops.Invalid):
                gitops.bundle(request, "team-a", self.config, CATALOG)
        with self.assertRaises(gitops.Invalid):
            gitops.decode('{"project":"team-a","project":"team-b"}')

    def test_secret_file_and_manifest_tampering(self):
        cases = (
            ("desired/demo/secret.json", '{"kind":"Secret"}'),
            ("desired/demo/cluster.json", '{"kind":"Secret"}'),
            (".gitlab-ci.yml", "{}"),
        )
        for path, content in cases:
            with self.subTest(path=path):
                self.git("reset", "--hard", self.base)
                gitops.write_bundle(self.repo, self.generated)
                (self.repo / path).write_text(content)
                self.commit()
                with self.assertRaises(gitops.Invalid):
                    self.check()

    def test_merged_tree_quota_is_shared_by_both_engines(self):
        project = self.config["projects"]["team-a"]
        project.update(offerings=["postgres-dev@1", "mysql-dev@1"], maxInstances=1)
        gitops.write_bundle(self.repo, self.generated)
        self.commit()
        self.check()
        self.base = self.git("rev-parse", "HEAD").strip()
        request = {"project": "team-a", "instance": "alt-db", "offering": "mysql-dev@1"}
        gitops.write_bundle(self.repo, gitops.bundle(request, "team-a", self.config, CATALOG))
        self.commit()
        with self.assertRaisesRegex(gitops.Invalid, "quota"):
            self.check()
        project["maxInstances"] = 2
        self.check()

    def test_symlink_rejected(self):
        gitops.write_bundle(self.repo, self.generated)
        request = self.repo / "requests/demo.json"
        request.unlink()
        request.symlink_to("../desired/demo/cluster.json")
        self.commit()
        with self.assertRaises(gitops.Invalid):
            self.check()

    def test_project_namespaces_and_argocd_allowlist(self):
        config = deepcopy(self.config)
        config["projects"]["team-b"]["clientNamespace"] = "db-a"
        with self.assertRaises(gitops.Invalid):
            gitops.environment(config)
        scope, app = gitops.argo_resources(self.config, "team-a")
        self.assertEqual(scope["spec"]["clusterResourceWhitelist"], [])
        self.assertEqual(app["spec"]["destination"]["namespace"], "db-a")
        policy = gitops.decode(self.generated["desired/demo/network-policy.json"])
        client = policy["spec"]["ingress"][1]
        self.assertEqual(client["from"][0]["namespaceSelector"]["matchLabels"],
                         {"kubernetes.io/metadata.name": "app-a"})
        self.assertEqual(client["ports"], [{"port": 5432, "protocol": "TCP"}])


if __name__ == "__main__":
    unittest.main()
