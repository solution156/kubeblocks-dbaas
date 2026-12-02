import json
import unittest

from dbaas import gitops, postgresql_ops
from test_gitops import CATALOG, fixture


SETTINGS = {
    "source": "drill-source", "restore": "drill-restore", "run": "drill-a",
    "backupRepo": "verified-repo", "backupStorageClass": "fixture-rwx", "backupCapacity": "20Gi",
}


class PostgreSQLOpsTests(unittest.TestCase):
    def test_restore_keeps_engine_and_storage_keys(self):
        objects = postgresql_ops.drill_objects(SETTINGS, "team-a", fixture(), CATALOG)
        source = objects["source"][-1]
        target = objects["restore"][-1]
        backup = objects["backup"][0]
        self.assertNotEqual(source["metadata"]["name"], target["metadata"]["name"])
        self.assertEqual(source["spec"]["componentSpecs"], target["spec"]["componentSpecs"])
        self.assertEqual(source["spec"]["backup"]["repoName"], objects["repo"][0]["metadata"]["name"])
        self.assertEqual(source["metadata"]["annotations"]["dbaas.kubeblocks.io/restore-drill"], "drill-a")
        self.assertNotIn("backup", target["spec"])
        restore = json.loads(target["metadata"]["annotations"]["kubeblocks.io/restore-from-backup"])
        self.assertEqual(restore["postgresql"]["name"], backup["metadata"]["name"])
        self.assertEqual(restore["postgresql"]["namespace"], "db-a")
        self.assertEqual(backup["spec"]["deletionPolicy"], "Retain")
        ingress = objects["source"][0]["spec"]["ingress"][-1]
        self.assertEqual(ingress["from"][0]["podSelector"]["matchLabels"], {
            "dataprotection.kubeblocks.io/backup-policy": backup["spec"]["backupPolicyName"]})
        self.assertEqual(len(objects["restore"][0]["spec"]["ingress"]), 2)

    def test_same_target_and_shared_storage_are_rejected(self):
        for changes in ({"restore": SETTINGS["source"]}, {"backupStorageClass": "fixture-rwo"},
                        {"backupCapacity": "0Gi"}):
            with self.subTest(changes=changes), self.assertRaises(gitops.Invalid):
                postgresql_ops.drill_objects(dict(SETTINGS, **changes), "team-a", fixture(), CATALOG)

    def test_monitor_selects_single_project_and_limits_ingress(self):
        policy, monitor, rules = postgresql_ops.monitoring(fixture(), "team-a", {
            "namespace": "monitoring", "collectorPodLabels": {"app": "prometheus"},
            "discoveryLabels": {"release": "fixture"},
        })
        self.assertEqual(monitor["spec"]["namespaceSelector"]["matchNames"], ["db-a"])
        self.assertEqual(policy["spec"]["ingress"][0]["ports"][0]["port"], 9187)
        self.assertIn('dbaas_project="team-a"', rules["spec"]["groups"][0]["rules"][0]["expr"])
