import json
import os
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from subprocess import CompletedProcess

import zone


class ZoneTests(unittest.TestCase):
    def test_domain_error_inside_success(self):
        row = dict(dname=zone.ZONE, result="error", error_code="DOMAIN_IS_NOT_USE_REGRU_NSS")
        with self.assertRaisesRegex(RuntimeError, "DOMAIN_IS_NOT_USE_REGRU_NSS"):
            zone.domain_result("zone/nop", dict(result="success", answer=dict(domains=[row])))

    def test_different_domain(self):
        row = dict(dname="example.com", result="success")
        with self.assertRaises(RuntimeError):
            zone.domain_result("zone/get_resource_records", dict(result="success", answer=dict(domains=[row])))

    def test_import_mx_once_and_resume(self):
        row = {"rrs": [dict(subname="@", rectype="MX", prio=n, content=f"mx{n}.example.org.")
                       for n in (10, 20)]}
        records = zone.live_records(row)
        address = 'module.dns.regru_dns_mx_record.this["@"]'
        self.assertIn(("@", "MX", 20, "mx20.example.org"), records)
        self.assertEqual(list(zone.import_list(records, records, [])), [(address, zone.ZONE + "/@")])
        self.assertEqual(list(zone.import_list(records, records, [address])), [])
        self.assertEqual(list(zone.import_list(records, set(), [])), [])

    def test_conflict_before_import(self):
        with self.assertRaises(RuntimeError):
            list(zone.import_list(set(), {("@", "A", 0, "192.0.2.1")}, []))

    def test_no_destructive_migration(self):
        old = dict(zone=zone.ZONE, name="www", records=["192.0.2.1"])
        new = dict(old, records=["192.0.2.2"])
        change = dict(actions=["update"], before=old, after=new)
        plan = dict(resource_changes=[dict(address='module.dns.regru_dns_a_record.this["www"]', change=change)])
        with self.assertRaises(RuntimeError):
            zone.check_changes(plan, True)
        new["records"].append("192.0.2.1")
        zone.check_changes(plan, True)
        change["actions"] = ["delete", "create"]
        with self.assertRaises(RuntimeError):
            zone.check_changes(plan, False)

    @patch.dict(os.environ, {"TF_LOG": "DEBUG", "TF_LOG_PROVIDER": "TRACE", "TF_CLI_ARGS": "-debug"})
    @patch("zone.subprocess.run")
    def test_no_trace_or_encoded_secret(self, execute):
        execute.return_value = CompletedProcess([], 1, b"", b"password=test%2Bmarker")
        with self.assertRaisesRegex(RuntimeError, "заблокирован"):
            zone.terraform(dict(username="sample-account", password="test+marker"), "plan")
        env = execute.call_args.kwargs["env"]
        self.assertFalse(any(k.startswith(("TF_LOG", "TF_CLI_ARGS")) for k in env))

    @patch.dict(os.environ, {"GITHUB_ACTIONS": "false"})
    @patch("zone.credentials", return_value={"username": "sample", "password": "fake"})
    @patch("zone.terraform", return_value=b"")
    @patch("zone.request", side_effect=RuntimeError("DOMAIN_IS_NOT_USE_REGRU_NSS"))
    def test_migration_stops_at_zone_nop(self, api, tf, creds):
        with self.assertRaisesRegex(RuntimeError, "DOMAIN_IS_NOT_USE_REGRU_NSS"):
            zone.run("migrate")
        api.assert_called_once_with(creds.return_value, "zone/nop")
        self.assertEqual([call.args[1] for call in tf.call_args_list], ["init", "validate"])

    @patch.dict(os.environ, {"GITHUB_ACTIONS": "false"})
    @patch("zone.credentials", return_value={"username": "sample", "password": "fake"})
    @patch("zone.terraform")
    @patch("zone.request")
    def test_partial_mx_migration_and_ttl(self, api, tf, creds):
        servers = [dict(priority=n, servers=[f"mx{n}.example.org"]) for n in (10, 20)]
        records = [dict(subname="@", rectype="MX", prio=n, content=f"mx{n}.example.org.")
                   for n in (10, 20)]
        config = dict(sets={"MX": {"@": servers}, "A": {}, "AAAA": {}, "TXT": {}},
                      ttl=600, minimum_ttl=300)
        address = 'module.dns.regru_dns_mx_record.this["@"]'
        values = dict(zone=zone.ZONE, name="@", record=servers)
        resource = dict(type="regru_dns_mx_record", values=values)
        module = dict(address="module.dns", resources=[resource])
        plan = dict(planned_values=dict(root_module=dict(child_modules=[module])),
                    resource_changes=[dict(address=address, change=dict(
                        actions=["update"], before=dict(values, record=servers[:1]), after=values))])
        api.side_effect = [{}, dict(rrs=records[:1]), dict(rrs=records), {}]
        tf.side_effect = lambda _, cmd, *args, **kw: json.dumps(plan).encode() if cmd == "show" else b""
        with tempfile.TemporaryDirectory() as tmp, patch.object(zone, "STATE", Path(tmp) / "state"), \
                patch.object(zone, "CONFIG", config):
            zone.run("migrate")
        self.assertEqual([x.args[1] for x in tf.call_args_list],
                         ["init", "validate", "import", "plan", "show", "apply", "plan"])
        self.assertIn("-parallelism=1", tf.call_args_list[-2].args)
        self.assertIn("-detailed-exitcode", tf.call_args_list[-1].args)
        api.assert_called_with(creds.return_value, "zone/update_soa", ttl=600, minimum_ttl=300)


if __name__ == "__main__":
    unittest.main()
