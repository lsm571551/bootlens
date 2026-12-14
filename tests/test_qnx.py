"""The QNX knowledge tables, pinned so a refactor cannot quietly change them."""

from __future__ import annotations

import os
import unittest

from tests.support import ROOT

from bootlens import qnx


def paths(name, argv):
    return [resource.path for resource in qnx.published_paths(name, [name] + argv)]


class SerialDriverTests(unittest.TestCase):
    def test_units_from_the_u_option(self):
        self.assertEqual(paths("devc-ser8250", ["-u1", "0x3f8,4", "-u2", "0x2f8,3"]),
                         ["/dev/ser1", "/dev/ser2"])

    def test_joined_unit_option(self):
        self.assertEqual(paths("devc-serpl011", ["-u1", "0x21c0000,64"]), ["/dev/ser1"])

    def test_positional_ports_number_from_one(self):
        self.assertEqual(paths("devc-ser8250", ["3f8,4", "-b", "38400", "2f8,3"]),
                         ["/dev/ser1", "/dev/ser2"])

    def test_no_ports_means_one_device(self):
        self.assertEqual(paths("devc-ser8250", []), ["/dev/ser1"])


class ConsoleDriverTests(unittest.TestCase):
    def test_default_is_four_consoles(self):
        self.assertEqual(paths("devc-con", []),
                         ["/dev/con1", "/dev/con2", "/dev/con3", "/dev/con4"])

    def test_count_option(self):
        self.assertEqual(paths("devc-con", ["-n2"]), ["/dev/con1", "/dev/con2"])

    def test_nine_is_the_maximum(self):
        self.assertEqual(len(paths("devc-con", ["-n", "12"])), 9)

    def test_hid_variant_matches_the_same_profile(self):
        self.assertEqual(len(paths("devc-con-hid", ["-n4"])), 4)


class OtherDaemonTests(unittest.TestCase):
    def test_slogger_uses_slog2_nodes(self):
        resources = qnx.published_paths("slogger2", ["slogger2"])
        self.assertEqual([resource.path for resource in resources], ["/dev/slog2"])
        self.assertTrue(resources[0].matches("/dev/slog2/error"))

    def test_random_paths(self):
        self.assertEqual(paths("random", []), ["/dev/random", "/dev/urandom"])

    def test_block_driver_only_publishes_what_it_is_asked_for(self):
        self.assertEqual(paths("devb-eide", ["blk=1"]), ["/dev/hd0"])
        self.assertEqual(paths("devb-eide", ["cd=1"]), ["/dev/cd0"])
        self.assertEqual(paths("devb-eide", []), [])

    def test_unknown_program_publishes_nothing(self):
        self.assertEqual(paths("telemetry-service", ["-d", "/dev/ser1"]), [])


class ClassificationTests(unittest.TestCase):
    def test_long_running_programs(self):
        for name in ("devc-ser8250", "devb-eide", "io-pkt-v6-hc", "pipe", "slogger2",
                     "screen", "fs-qnx6", "/proc/boot/devc-con"):
            self.assertTrue(qnx.is_long_running(name), name)

    def test_normal_programs_are_not_long_running(self):
        for name in ("demo-app", "ifconfig", "mount", "ksh"):
            self.assertFalse(qnx.is_long_running(name), name)

    def test_unmodelled_programs(self):
        for name in ("io-pkt-v6-hc", "io-sock", "fs-qnx6", "screen", "pipe"):
            self.assertTrue(qnx.is_unmodelled(name), name)
        self.assertFalse(qnx.is_unmodelled("devc-ser8250"))


class ConstantsTests(unittest.TestCase):
    def test_documented_constants(self):
        self.assertEqual(qnx.SCRIPT_PRIORITY, 10)
        self.assertEqual(qnx.DEFAULT_WAIT_SECONDS, 5.0)
        self.assertEqual(qnx.PRIORITY_MAX, 255)
        self.assertEqual(qnx.CLOCK_IST_PRIORITY, 254)
        self.assertEqual(qnx.IPI_IST_PRIORITY, 255)
        self.assertEqual(qnx.UNPRIVILEGED_MAX_PRIORITY, 63)
        self.assertEqual(qnx.QNX8_KERNEL, "procnto-smp-instr")
        self.assertEqual(qnx.DEFAULT_PREFIX, "proc/boot")

    def test_internal_commands(self):
        self.assertEqual(set(qnx.INTERNAL_COMMANDS),
                         {"display_msg", "procmgr_symlink", "reopen", "waitfor"})


class RuleDocumentationTests(unittest.TestCase):
    def test_every_rule_is_in_the_generated_catalogue(self):
        from bootlens.checks import RULES
        path = os.path.join(ROOT, "docs", "CHECKS.md")
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()
        for code in RULES:
            self.assertIn(code, text, "%s missing from docs/CHECKS.md" % code)

    def test_every_rule_has_a_qnx_reference(self):
        from bootlens.checks import RULES
        for rule in RULES.values():
            self.assertTrue(rule.reference.startswith("https://www.qnx.com/"), rule.code)
            self.assertTrue(rule.rationale, rule.code)


if __name__ == "__main__":
    unittest.main()
