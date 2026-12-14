"""End-to-end CLI behaviour, fix patches and CI-friendly exit codes."""

from __future__ import annotations

import io
import json
import os
import shutil
import unittest
from contextlib import redirect_stderr, redirect_stdout

from tests.support import SAMPLES, TempDirCase, file, wrap

from bootlens import cli


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class AuditCommandTests(TempDirCase):
    def test_clean_image_exits_zero(self):
        path = self.write("clean.build", wrap(
            "[pri=12] slogger2 &\n[pri=14] devc-ser8250 -u1 0x3f8,4 &\n"
            "waitfor /dev/ser1\nreopen /dev/ser1\n[pri=20] demo-app -d /dev/ser1 &",
            "slogger2\ndevc-ser8250\ndemo-app"))
        code, out, _ = run("audit", path, "--no-color")
        self.assertEqual(code, 0, out)
        self.assertIn("BootLens", out)

    def test_defective_image_exits_one(self):
        code, out, _ = run("audit", os.path.join(SAMPLES, "field-bug", "telemetry.build"),
                           "--no-color")
        self.assertEqual(code, 1)
        self.assertIn("BL1010", out)

    def test_fail_on_error_can_pass_with_warnings(self):
        path = self.write("warn.build", wrap("slogger2 &", "slogger2"))
        code, _, _ = run("audit", path, "--fail-on", "error")
        self.assertEqual(code, 0)

    def test_fail_on_none_never_fails(self):
        path = self.write("warn.build", wrap("slogger2 &", "slogger2"))
        code, _, _ = run("audit", path, "--fail-on", "none")
        self.assertEqual(code, 0)

    def test_missing_buildfile_exits_two(self):
        code, _, err = run("audit", self.tmp + "/missing.build")
        self.assertEqual(code, 2)
        self.assertIn("not found", err)

    def test_directory_target(self):
        source = os.path.join(SAMPLES, "rpi5-clean")
        target = os.path.join(self.tmp, "image")
        shutil.copytree(source, target)
        code, out, _ = run("audit", target, "--no-color")
        self.assertEqual(code, 0, out)

    def test_policy_is_discovered_next_to_the_buildfile(self):
        path = self.write("image.build", wrap("slogger2 &", "slogger2"))
        self.write("bootlens.toml", '[ignore]\nrules = ["BL1024", "BL1037", "BL1038"]\n')
        code, out, _ = run("audit", path, "--no-color")
        self.assertEqual(code, 0, out)
        self.assertIn("No findings", out)


class FormatTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.target = os.path.join(SAMPLES, "field-bug", "telemetry.build")

    def test_json_structure(self):
        code, out, _ = run("audit", self.target, "-f", "json", "--fail-on", "none")
        payload = json.loads(out)
        self.assertEqual(payload["tool"]["name"], "bootlens")
        self.assertEqual(payload["assessment"]["grade"], "F")
        self.assertTrue(payload["timeline"]["halted"])
        self.assertTrue(any(item["rule"] == "BL1010" for item in payload["findings"]))
        self.assertTrue(payload["image"]["entries"])

    def test_sarif_structure(self):
        code, out, _ = run("audit", self.target, "-f", "sarif", "--fail-on", "none")
        payload = json.loads(out)
        self.assertEqual(payload["version"], "2.1.0")
        run_payload = payload["runs"][0]
        self.assertTrue(run_payload["tool"]["driver"]["rules"])
        first = run_payload["results"][0]
        self.assertIn("ruleId", first)
        self.assertEqual(first["locations"][0]["physicalLocation"]["region"]["startLine"] > 0, True)

    def test_html_report_is_written(self):
        output = os.path.join(self.tmp, "report.html")
        code, _, err = run("audit", self.target, "-f", "html", "-o", output, "--fail-on", "none")
        text = file(output)
        self.assertIn("<svg", text)
        self.assertIn("BL1010", text)
        self.assertIn("BootLens", text)

    def test_graph_dot_output(self):
        code, out, _ = run("graph", self.target)
        self.assertEqual(code, 0)
        self.assertIn("digraph bootlens", out)
        code, svg, _ = run("graph", self.target, "-f", "svg")
        self.assertTrue(svg.startswith("<svg"))

    def test_rules_listing(self):
        code, out, _ = run("rules")
        self.assertEqual(code, 0)
        self.assertIn("BL1020", out)
        code, detail, _ = run("rules", "BL1020")
        self.assertIn("Consumer starts before its driver is ready", detail)
        self.assertIn("qnx.com", detail)
        code, _, err = run("rules", "BL9999")
        self.assertEqual(code, 2)


class FixCommandTests(TempDirCase):
    def test_check_reports_available_fixes(self):
        path = self.write("bug.build", wrap(
            "[pri=11] devc-ser8250 -u1 0x3f8,4 &\n[pri=15] gps-bridge -d /dev/ser1 &",
            "devc-ser8250\ngps-bridge"))
        code, _, err = run("fix", path, "--check")
        self.assertEqual(code, 1)
        self.assertIn("fix(es) available", err)

    def test_writes_waitfor_and_background(self):
        path = self.write("bug.build", wrap(
            "[pri=11] devc-ser8250 -u1 0x3f8,4 &\n[pri=15] gps-bridge -d /dev/ser1 &\n"
            "[pri=10] devc-con -n2",
            "devc-ser8250\ngps-bridge\ndevc-con"))
        code, diff, _ = run("fix", path)
        self.assertEqual(code, 0)
        self.assertIn("+waitfor /dev/ser1", diff)
        self.assertIn("+[pri=10] devc-con -n2 &", diff)
        code, _, _ = run("fix", path, "--write")
        patched = file(path)
        self.assertIn("waitfor /dev/ser1", patched)
        self.assertIn("devc-con -n2 &\n", patched)
        # Re-audit: the two repaired rules are gone.
        code, out, _ = run("audit", path, "--no-color")
        self.assertNotIn("BL1010", out)
        self.assertNotIn("BL1020", out)

    def test_nothing_to_fix(self):
        path = self.write("clean.build", wrap("[pri=12] slogger2 &", "slogger2"))
        code, _, err = run("fix", path, "--check")
        self.assertEqual(code, 0)
        self.assertIn("nothing to fix", err)

    def test_external_script_is_patched_where_it_lives(self):
        source = os.path.join(SAMPLES, "external-script")
        target = os.path.join(self.tmp, "external")
        shutil.copytree(source, target)
        code, _, _ = run("fix", os.path.join(target, "board.build"), "--write")
        patched = file(os.path.join(target, "startup.sh"))
        self.assertIn("waitfor /dev/ser1", patched)


class ScanCommandTests(TempDirCase):
    def test_scan_finds_every_sample(self):
        code, out, _ = run("scan", SAMPLES)
        self.assertIn("telemetry.build", out)
        self.assertIn("rpi5.build", out)

    def test_scan_json(self):
        code, out, _ = run("scan", SAMPLES, "-f", "json")
        rows = json.loads(out)
        self.assertTrue(any(row["image"].endswith("telemetry.build") for row in rows))

    def test_scan_without_buildfiles_exits_two(self):
        os.makedirs(os.path.join(self.tmp, "empty"))
        code, _, err = run("scan", os.path.join(self.tmp, "empty"))
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
