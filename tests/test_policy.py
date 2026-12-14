"""Policy files: the team's own thresholds, latencies and suppressions."""

from __future__ import annotations

import unittest

from tests.support import TempDirCase

from bootlens.policy import Policy, PolicyError


class PolicyLoadingTests(TempDirCase):
    def test_toml_policy(self):
        path = self.write("bootlens.toml", """
[general]
fail_on = "error"
max_cpus = 8
require_explicit_priority = false
strict_waitfor = true

[timeline]
budget_seconds = 4.5
spawn_cost = 0.02
exec_cost = 0.1
display_cost = 0.001
default_latency = 0.02
assume_unverifiable_ready = false

[latency]
"devc-ser*" = 0.35
slogger2 = 0.02

[severity]
BL1024 = "info"

[ignore]
rules = ["BL1033"]
paths = ["*/vendor/*"]

[[resources]]
command = "my-service"
publishes = ["/dev/myservice", "/dev/myservice/control"]
""")
        policy = Policy.load(path)
        self.assertEqual(policy.fail_on, "error")
        self.assertEqual(policy.max_cpus, 8)
        self.assertFalse(policy.require_explicit_priority)
        self.assertTrue(policy.strict_waitfor)
        self.assertEqual(policy.budget_seconds, 4.5)
        self.assertAlmostEqual(policy.display_cost, 0.001)
        self.assertFalse(policy.assume_unverifiable_ready)
        self.assertAlmostEqual(policy.latency_for("devc-ser8250"), 0.35)
        self.assertAlmostEqual(policy.latency_for("/proc/boot/slogger2"), 0.02)
        self.assertEqual(policy.severity_for("BL1024", "warning"), "info")
        self.assertEqual(policy.resources["my-service"][0], "/dev/myservice")
        self.assertTrue(policy.ignores("BL1033", "src/vendor/a.build"))
        self.assertFalse(policy.ignores("BL1002", "app.build"))
        self.assertTrue(policy.ignores("BL1002", "src/vendor/a.build"))

    def test_json_policy(self):
        path = self.write("bootlens.json", """{
  "general": {"fail_on": "info", "max_cpus": 2},
  "timeline": {"budget_seconds": 3},
  "latency": {"devc-ser8250": 0.5},
  "ignore": {"rules": ["BL1038"]}
}""")
        policy = Policy.load(path)
        self.assertEqual(policy.fail_on, "info")
        self.assertEqual(policy.max_cpus, 2)
        self.assertAlmostEqual(policy.budget_seconds, 3.0)
        self.assertAlmostEqual(policy.latency_for("devc-ser8250"), 0.5)
        self.assertIn("BL1038", policy.ignore_rules)

    def test_invalid_fail_on(self):
        path = self.write("bootlens.toml", '[general]\nfail_on = "sometimes"\n')
        with self.assertRaises(PolicyError):
            Policy.load(path)

    def test_missing_file(self):
        with self.assertRaises(PolicyError):
            Policy.load(self.tmp + "/nope.toml")

    def test_unknown_severity_is_ignored(self):
        policy = Policy(severity={"BL1002": "catastrophic"})
        self.assertEqual(policy.severity_for("BL1002", "error"), "error")

    def test_fail_thresholds(self):
        class F:
            def __init__(self, severity):
                self.severity = severity

        policy = Policy(fail_on="warning")
        self.assertTrue(policy.fails([F("warning")]))
        self.assertFalse(policy.fails([F("info")]))
        policy.fail_on = "none"
        self.assertFalse(policy.fails([F("error")]))

    def test_no_policy_uses_defaults(self):
        policy = Policy.load(None)
        self.assertEqual(policy.fail_on, "warning")
        self.assertEqual(policy.max_cpus, 4)


if __name__ == "__main__":
    unittest.main()
