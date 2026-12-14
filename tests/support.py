"""Shared helpers for the BootLens test-suite (stdlib unittest only)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from bootlens.analysis import build_plan, simulate  # noqa: E402
from bootlens.assessment import Assessment  # noqa: E402
from bootlens.buildfile import BuildfileParser  # noqa: E402
from bootlens.checks import Context, run_checks  # noqa: E402
from bootlens.policy import Policy  # noqa: E402

SAMPLES = os.path.join(ROOT, "samples")

BOOT = """\
[image=0x80000]
[virtual=x86_64,elf] .boot = {
    startup-x86_64 -W -P 2
    PATH=/proc/boot:/bin
    LD_LIBRARY_PATH=/proc/boot:/lib
    procnto-smp-instr -v
}
"""


def wrap(script_lines: str, files: str = "", extra: str = "") -> str:
    """Build a complete, otherwise-clean buildfile around a script body."""
    return (
        BOOT
        + extra
        + "\n[+script] .script = {\n"
        + script_lines
        + "\n}\n\n"
        + (files or "slogger2\n")
    )


def audit(text: str, policy: Policy = None, source: str = "test.build"):
    image = BuildfileParser().parse_text(text, source)
    policy = policy or Policy()
    plan = build_plan(image, policy)
    timeline = simulate(plan)
    findings = run_checks(Context(image=image, plan=plan, timeline=timeline, policy=policy))
    assessment = Assessment.compute(findings, timeline, policy)
    return image, plan, timeline, findings, assessment


def codes(findings) -> list:
    return [finding.rule for finding in findings]


def file(path: str) -> str:
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


class TempDirCase(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.tmp = self._dir.name

    def tearDown(self) -> None:
        self._dir.cleanup()

    def write(self, name: str, content: str) -> str:
        path = os.path.join(self.tmp, name)
        parent = os.path.dirname(path)
        if parent and not os.path.isdir(parent):
            os.makedirs(parent)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)
        return path
