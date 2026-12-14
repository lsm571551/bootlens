"""The rules: one test per documented failure mode, plus the false positives."""

from __future__ import annotations

import unittest

from tests.support import BOOT, audit, wrap

from bootlens.policy import Policy


def has(findings, code, severity=None):
    for finding in findings:
        if finding.rule == code and (severity is None or finding.severity == severity):
            return True
    return False


def only(findings, code):
    return [finding for finding in findings if finding.rule == code]


CLEAN_SCRIPT = """\
    [pri=12] slogger2 &
    [pri=14] devc-ser8250 -u1 0x3f8,4 &
    waitfor /dev/ser1 4
    reopen /dev/ser1
    [pri=20] demo-app -d /dev/ser1 &"""

CLEAN_FILES = """\
slogger2
devc-ser8250
demo-app
libc.so"""


class BaselineTests(unittest.TestCase):
    def test_clean_image_has_no_errors_or_warnings(self):
        _, _, _, findings, assessment = audit(wrap(CLEAN_SCRIPT, CLEAN_FILES))
        self.assertFalse([f for f in findings if f.severity in ("error", "warning")], findings)
        self.assertGreaterEqual(assessment.score, 95)
        self.assertEqual(assessment.grade, "A")

    def test_kernel_must_be_the_8_0_variant(self):
        _, _, _, findings, _ = audit(wrap("slogger2 &", "slogger2").replace(
            "procnto-smp-instr", "procnto-instr"))
        self.assertTrue(has(findings, "BL1002", "error"))

    def test_missing_kernel_line(self):
        text = wrap("slogger2 &", "slogger2").replace("    procnto-smp-instr -v\n", "")
        _, _, _, findings, _ = audit(text)
        self.assertTrue(has(findings, "BL1002", "error"))

    def test_missing_startup_program(self):
        text = wrap("slogger2 &", "slogger2").replace("    startup-x86_64 -W -P 2\n", "")
        _, _, _, findings, _ = audit(text)
        self.assertTrue(has(findings, "BL1003", "error"))

    def test_bootstrap_without_path(self):
        text = wrap("slogger2 &", "slogger2").replace(
            "    PATH=/proc/boot:/bin\n", "")
        _, _, _, findings, _ = audit(text)
        self.assertTrue(has(findings, "BL1004", "warning"))

    def test_image_without_script(self):
        _, _, _, findings, _ = audit(BOOT)
        self.assertTrue(has(findings, "BL1005", "warning"))

    def test_no_bootstrap_file(self):
        _, _, _, findings, _ = audit("libc.so\n")
        self.assertTrue(has(findings, "BL1001", "error"))


class ForegroundTests(unittest.TestCase):
    def test_foreground_driver_is_fatal_and_halts_the_model(self):
        _, _, timeline, findings, assessment = audit(wrap("devc-con -n2", "devc-con"))
        self.assertTrue(has(findings, "BL1010", "error"))
        self.assertTrue(timeline.halted)
        self.assertTrue(assessment.halted)
        self.assertIn("stops", assessment.headline)

    def test_backgrounded_driver_is_fine(self):
        _, _, _, findings, _ = audit(wrap("[pri=12] devc-con -n2 &", "devc-con"))
        self.assertFalse(has(findings, "BL1010"))

    def test_unknown_program_in_the_foreground_is_not_flagged(self):
        # A normal program that exits is exactly what the script is for.
        _, _, _, findings, _ = audit(wrap("[pri=12] demo-app &", "demo-app"),
                                     Policy())
        self.assertFalse(has(findings, "BL1010"))


class WaitForTests(unittest.TestCase):
    def test_missing_waitfor_before_consumer(self):
        script = """\
    [pri=14] devc-ser8250 -u1 0x3f8,4 &
    [pri=20] demo-app -d /dev/ser1 &"""
        _, _, _, findings, _ = audit(wrap(script, "devc-ser8250\ndemo-app"))
        hits = only(findings, "BL1020")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].severity, "error")
        self.assertEqual(hits[0].data["fix"]["action"], "insert_waitfor")
        self.assertEqual(hits[0].data["fix"]["path"], "/dev/ser1")

    def test_waitfor_silences_the_race(self):
        script = """\
    [pri=14] devc-ser8250 -u1 0x3f8,4 &
    waitfor /dev/ser1
    [pri=20] demo-app -d /dev/ser1 &"""
        _, _, _, findings, _ = audit(wrap(script, "devc-ser8250\ndemo-app"))
        self.assertFalse(has(findings, "BL1020"))

    def test_consumer_before_publisher_is_reported(self):
        script = """\
    [pri=20] demo-app -d /dev/ser1 &
    [pri=14] devc-ser8250 -u1 0x3f8,4 &"""
        _, _, _, findings, _ = audit(wrap(script, "devc-ser8250\ndemo-app"))
        self.assertTrue(has(findings, "BL1020", "error"))

    def test_orphan_waitfor_costs_its_timeout(self):
        script = "    [pri=12] slogger2 &\n    waitfor /dev/ser3 5"
        _, _, timeline, findings, _ = audit(wrap(script, "slogger2"))
        self.assertTrue(has(findings, "BL1021", "warning"))
        self.assertAlmostEqual(timeline.total, 5.01, places=2)

    def test_orphan_waitfor_is_unverifiable_when_a_driver_is_unmodelled(self):
        script = """\
    [pri=12] slogger2 &
    [pri=15] io-pkt-v6-hc -d e1000 &
    waitfor /dev/socket"""
        _, _, timeline, findings, _ = audit(wrap(script, "slogger2\nio-pkt-v6-hc"))
        self.assertTrue(has(findings, "BL1021", "info"))
        self.assertLess(timeline.total, 1.0)

    def test_strict_waitfor_policy_turns_it_into_an_error(self):
        policy = Policy(strict_waitfor=True)
        _, _, _, findings, _ = audit(wrap("    waitfor /dev/nothing 2", "slogger2"), policy)
        self.assertTrue(has(findings, "BL1021", "error"))

    def test_waitfor_on_an_image_path_is_a_no_op(self):
        script = "    waitfor /dev/console\n    [pri=12] slogger2 &"
        _, _, timeline, findings, _ = audit(wrap(script, "slogger2\n[type=link] /dev/console=/dev/ser1"))
        self.assertTrue(has(findings, "BL1021", "info"))
        self.assertAlmostEqual(timeline.total, 0.01, places=2)

    def test_waitfor_before_its_publisher_is_reported(self):
        script = """\
    waitfor /dev/ser1
    [pri=14] devc-ser8250 -u1 0x3f8,4 &
    [pri=20] demo-app -d /dev/ser1 &"""
        _, _, _, findings, _ = audit(wrap(script, "devc-ser8250\ndemo-app"))
        messages = [f.message for f in only(findings, "BL1021")]
        self.assertTrue(any("publisher starts later" in message for message in messages), messages)

    def test_reopen_without_console_driver(self):
        script = "    reopen /dev/con1\n    [pri=12] slogger2 &"
        _, _, _, findings, _ = audit(wrap(script, "slogger2"))
        self.assertTrue(has(findings, "BL1022", "warning"))

    def test_console_output_before_reopen(self):
        script = """\
    display_msg "booting"
    [pri=14] devc-ser8250 -u1 0x3f8,4 &
    waitfor /dev/ser1
    reopen /dev/ser1"""
        _, _, _, findings, _ = audit(wrap(script, "devc-ser8250"))
        self.assertTrue(has(findings, "BL1023", "warning"))

    def test_no_console_warning_when_reopen_comes_first(self):
        script = """\
    [pri=14] devc-ser8250 -u1 0x3f8,4 &
    waitfor /dev/ser1
    reopen /dev/ser1
    display_msg "booting\""""
        _, _, _, findings, _ = audit(wrap(script, "devc-ser8250"))
        self.assertFalse(has(findings, "BL1023"))

    def test_consumer_of_an_unpublished_path(self):
        _, _, _, findings, _ = audit(wrap("[pri=12] cat /dev/nothing &", "cat"))
        self.assertTrue(has(findings, "BL1027", "warning"))


class ExecutableTests(unittest.TestCase):
    def test_missing_executable(self):
        _, _, _, findings, _ = audit(wrap("[pri=12] ghost-tool &", ""))
        self.assertTrue(has(findings, "BL1011", "warning"))

    def test_mounted_filesystem_makes_it_unverifiable(self):
        script = """\
    [pri=12] devb-eide blk=1 &
    waitfor /dev/hd0
    [pri=13] mount -t qnx6 /dev/hd0t179 /
    [pri=20] ghost-tool &"""
        _, _, _, findings, _ = audit(wrap(script, "devb-eide\nmount"))
        hits = only(findings, "BL1011")
        self.assertTrue(any(finding.severity == "info" for finding in hits), hits)

    def test_directory_import_makes_it_unverifiable(self):
        text = wrap("[pri=12] ghost-tool &", "[type=dir] /usr/bin=/opt/bin")
        _, _, _, findings, _ = audit(text)
        self.assertTrue(has(findings, "BL1011", "info"))


class PriorityTests(unittest.TestCase):
    def test_implicit_priority_is_a_warning(self):
        _, _, _, findings, _ = audit(wrap("slogger2 &", "slogger2"))
        self.assertTrue(has(findings, "BL1024", "warning"))

    def test_explicit_priority_silences_it(self):
        _, _, _, findings, _ = audit(wrap("[pri=12] slogger2 &", "slogger2"))
        self.assertFalse(has(findings, "BL1024"))

    def test_priority_zero(self):
        _, _, _, findings, _ = audit(wrap("[pri=0] slogger2 &", "slogger2"))
        self.assertTrue(has(findings, "BL1025", "error"))

    def test_priority_above_max(self):
        _, _, _, findings, _ = audit(wrap("[pri=300] slogger2 &", "slogger2"))
        self.assertTrue(has(findings, "BL1025", "error"))

    def test_reserved_ist_priority(self):
        _, _, _, findings, _ = audit(wrap("[pri=254] slogger2 &", "slogger2"))
        self.assertTrue(has(findings, "BL1025", "error"))

    def test_privileged_but_legal_priority_is_a_note(self):
        _, _, _, findings, _ = audit(wrap("[pri=80] slogger2 &", "slogger2"))
        self.assertTrue(has(findings, "BL1025", "info"))

    def test_driver_below_the_script_thread(self):
        _, _, _, findings, _ = audit(wrap("[pri=8] slogger2 &", "slogger2"))
        self.assertTrue(has(findings, "BL1028", "info"))

    def test_cpu_index_beyond_the_core_count(self):
        _, _, _, findings, _ = audit(wrap("[pri=12 cpu=3] slogger2 &", "slogger2"))
        self.assertTrue(has(findings, "BL1026", "warning"))

    def test_cpu_index_within_range(self):
        _, _, _, findings, _ = audit(wrap("[pri=12 cpu=1] slogger2 &", "slogger2"))
        self.assertFalse(has(findings, "BL1026"))

    def test_fifo_policy_is_accepted(self):
        image, plan, _, findings, _ = audit(wrap("[pri=20f] slogger2 &", "slogger2"))
        self.assertEqual(plan.steps[0].command.modifiers.policy, "f")
        self.assertFalse(has(findings, "BL1025"))


class ImageTests(unittest.TestCase):
    def test_duplicate_target(self):
        _, _, _, findings, _ = audit(wrap("[pri=12] slogger2 &", "slogger2\nslogger2"))
        self.assertTrue(has(findings, "BL1030", "error"))

    def test_dupignore_downgrades_duplicate(self):
        text = wrap("[pri=12] slogger2 &", "slogger2\nslogger2").replace(
            "[image=0x80000]", "[image=0x80000]\n[+dupignore]")
        _, _, _, findings, _ = audit(text)
        self.assertTrue(has(findings, "BL1030", "info"))

    def test_file_under_a_symlink(self):
        files = "slogger2\n[type=link] /usr/lib=/lib\n/usr/lib/libx.so=libx.so"
        _, _, _, findings, _ = audit(wrap("[pri=12] slogger2 &", files))
        self.assertTrue(has(findings, "BL1031", "error"))

    def test_world_writable_numeric(self):
        _, _, _, findings, _ = audit(wrap("[pri=12] slogger2 &", "[perms=777] slogger2"))
        self.assertTrue(has(findings, "BL1032", "warning"))

    def test_world_writable_symbolic(self):
        _, _, _, findings, _ = audit(wrap("[pri=12] slogger2 &", "[perms=o+w] slogger2"))
        self.assertTrue(has(findings, "BL1032", "warning"))

    def test_private_perms_are_fine(self):
        _, _, _, findings, _ = audit(wrap("[pri=12] slogger2 &", "[perms=755] slogger2"))
        self.assertFalse(has(findings, "BL1032"))

    def test_raw_binary_is_a_note(self):
        _, _, _, findings, _ = audit(wrap("[pri=12] slogger2 &", "[+raw] slogger2"))
        self.assertTrue(has(findings, "BL1033", "info"))

    def test_dangling_symlink_inside_the_image(self):
        files = "slogger2\n[type=link] /proc/boot/libq.so=/proc/boot/missing.so"
        _, _, _, findings, _ = audit(wrap("[pri=12] slogger2 &", files))
        self.assertTrue(has(findings, "BL1035", "warning"))

    def test_two_drivers_on_the_same_serial_unit(self):
        script = """\
    [pri=14] devc-ser8250 -u1 0x3f8,4 &
    [pri=14] devc-ser8250 -u1 0x2f8,3 &"""
        _, _, _, findings, _ = audit(wrap(script, "devc-ser8250"))
        self.assertTrue(has(findings, "BL1036", "error"))

    def test_missing_ram_ceiling(self):
        _, _, _, findings, _ = audit(wrap("[pri=12] slogger2 &", "slogger2"))
        self.assertTrue(has(findings, "BL1037", "info"))

    def test_proc_boot_prefix_note(self):
        _, _, _, findings, _ = audit(wrap("[pri=12] slogger2 &", "slogger2"))
        self.assertTrue(has(findings, "BL1038", "info"))

    def test_no_prefix_note_with_custom_mount(self):
        text = wrap("[pri=12] slogger2 &", "slogger2").replace(
            "[image=0x80000]", '[image=0x80000]\n[prefix=""]\n[mount="/ifs"]')
        _, _, _, findings, _ = audit(text)
        self.assertFalse(has(findings, "BL1038"))


class BudgetTests(unittest.TestCase):
    def test_budget_overrun(self):
        policy = Policy(budget_seconds=0.001)
        script = """\
    [pri=14] devc-ser8250 -u1 0x3f8,4 &
    waitfor /dev/ser1
    [pri=20] demo-app -d /dev/ser1 &"""
        _, _, _, findings, _ = audit(wrap(script, "devc-ser8250\ndemo-app"), policy)
        self.assertTrue(has(findings, "BL1034", "warning"))

    def test_budget_met(self):
        policy = Policy(budget_seconds=30.0)
        _, _, _, findings, _ = audit(wrap("[pri=12] slogger2 &", "slogger2"), policy)
        self.assertFalse(has(findings, "BL1034"))


class PolicyApplicationTests(unittest.TestCase):
    def test_severity_override(self):
        policy = Policy(severity={"BL1024": "info"})
        _, _, _, findings, _ = audit(wrap("slogger2 &", "slogger2"), policy)
        self.assertTrue(has(findings, "BL1024", "info"))

    def test_ignored_rule(self):
        policy = Policy(ignore_rules={"BL1024", "BL1037", "BL1038"})
        _, _, _, findings, _ = audit(wrap("slogger2 &", "slogger2"), policy)
        self.assertEqual(findings, [])

    def test_extra_resource_mapping(self):
        policy = Policy(resources={"my-service": ["/dev/myservice"]})
        script = """\
    [pri=12] my-service &
    waitfor /dev/myservice
    [pri=20] client -d /dev/myservice &"""
        _, _, _, findings, _ = audit(wrap(script, "my-service\nclient"), policy)
        self.assertFalse(has(findings, "BL1021"))
        self.assertFalse(has(findings, "BL1020"))


class SampleTests(unittest.TestCase):
    def test_field_bug_reports_the_five_documented_defects(self):
        import os
        from tests.support import SAMPLES
        from bootlens.buildfile import BuildfileParser
        from bootlens.analysis import build_plan, simulate
        from bootlens.checks import Context, run_checks

        path = os.path.join(SAMPLES, "field-bug", "telemetry.build")
        image = BuildfileParser().parse(path)
        policy = Policy()
        plan = build_plan(image, policy)
        timeline = simulate(plan)
        findings = run_checks(Context(image=image, plan=plan, timeline=timeline, policy=policy))
        for code in ("BL1002", "BL1010", "BL1020", "BL1021", "BL1026"):
            self.assertTrue(has(findings, code), code)

    def test_clean_sample_is_clean(self):
        import os
        from tests.support import SAMPLES
        from bootlens.buildfile import BuildfileParser
        from bootlens.analysis import build_plan, simulate
        from bootlens.checks import Context, run_checks

        path = os.path.join(SAMPLES, "rpi5-clean", "rpi5.build")
        image = BuildfileParser().parse(path)
        plan = build_plan(image)
        timeline = simulate(plan)
        findings = run_checks(Context(image=image, plan=plan, timeline=timeline,
                                      policy=Policy()))
        self.assertFalse([f for f in findings if f.severity in ("error", "warning")], findings)


if __name__ == "__main__":
    unittest.main()
