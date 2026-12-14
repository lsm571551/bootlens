"""Machine-readable output for dashboards and diffing between builds."""

from __future__ import annotations

import json
from typing import List

from .. import __version__
from ..analysis import Plan
from ..assessment import Assessment
from ..checks import RULES
from ..model import Finding, Image, Timeline


def as_dict(image: Image, plan: Plan, timeline: Timeline, findings: List[Finding],
            assessment: Assessment) -> dict:
    diagnostics = [item.as_dict() for item in image.diagnostics]
    return {
        "tool": {"name": "bootlens", "version": __version__,
                 "spec": "QNX SDP 8.0 buildfile"},
        "image": {
            "path": image.path,
            "prefix": image.prefix,
            "mount": image.mount,
            "attributes": {key: str(value) for key, value in sorted(image.attrs.items())},
            "entries": [entry.as_dict() for entry in image.entries],
            "scripts": [
                {
                    "name": script.name,
                    "commands": [
                        {
                            "index": command.index,
                            "line": command.line,
                            "raw": command.raw,
                            "argv": command.argv,
                            "internal": command.internal,
                            "background": command.background,
                            "modifiers": command.modifiers.as_dict(),
                        }
                        for command in script.commands
                    ],
                }
                for script in image.scripts
            ],
        },
        "bootstrap": [
            {
                "startup": boot.startup,
                "kernel": boot.kernel,
                "env": boot.env,
                "line": boot.entry.line,
            }
            for boot in image.bootfiles
        ],
        "assessment": assessment.as_dict(),
        "timeline": timeline.as_dict(),
        "findings": [finding.as_dict() for finding in findings],
        "diagnostics": diagnostics,
        "rules": {
            code: {"title": rule.title, "severity": rule.severity,
                   "category": rule.category, "reference": rule.reference}
            for code, rule in RULES.items()
            if any(finding.rule == code for finding in findings)
        },
    }


def render(image: Image, plan: Plan, timeline: Timeline, findings: List[Finding],
           assessment: Assessment, **kwargs) -> str:
    return json.dumps(as_dict(image, plan, timeline, findings, assessment),
                      indent=2, ensure_ascii=False) + "\n"
