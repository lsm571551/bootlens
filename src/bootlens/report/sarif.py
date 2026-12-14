"""SARIF 2.1.0 output so a QNX image can fail a GitHub code-scanning gate.

The rule ids, help URIs and locations come straight from the checks, which
means a reviewer in GitHub sees the same sentence BootLens prints and a link to
the QNX manual page that justifies it.
"""

from __future__ import annotations

import json
from typing import Dict, List

from .. import __version__
from ..analysis import Plan
from ..assessment import Assessment
from ..checks import RULES
from ..model import Finding, Image, Timeline

_LEVEL = {"error": "error", "warning": "warning", "info": "note"}


def as_dict(image: Image, findings: List[Finding]) -> dict:
    used: Dict[str, dict] = {}
    for finding in findings:
        rule = RULES.get(finding.rule)
        if finding.rule in used or rule is None:
            continue
        used[finding.rule] = {
            "id": rule.code,
            "name": rule.title.replace(" ", ""),
            "shortDescription": {"text": rule.title},
            "fullDescription": {"text": rule.rationale},
            "helpUri": rule.reference,
            "defaultConfiguration": {"level": _LEVEL.get(rule.severity, "warning")},
            "properties": {"category": rule.category, "tags": ["qnx", "boot", "realtime"]},
        }

    results = []
    for finding in findings:
        rule = RULES.get(finding.rule)
        results.append({
            "ruleId": finding.rule,
            "ruleIndex": list(used).index(finding.rule) if finding.rule in used else 0,
            "level": _LEVEL.get(finding.severity, "warning"),
            "message": {"text": finding.message + ((" " + finding.detail) if finding.detail else "")},
            "locations": [{
                "physicalLocation": {
                    "artifactLocation": {"uri": finding.source.replace("\\", "/")},
                    "region": {"startLine": max(1, finding.line),
                               "startColumn": max(1, finding.column)},
                }
            }],
            "properties": {
                "hint": finding.hint,
                "category": rule.category if rule else "unknown",
                **({"fix": finding.data["fix"]} if "fix" in finding.data else {}),
            },
        })

    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {
                "driver": {
                    "name": "bootlens",
                    "version": __version__,
                    "informationUri": "https://github.com",
                    "rules": list(used.values()),
                }
            },
            "originalUriBaseIds": {"SRCROOT": {"uri": "file:///"}},
            "results": results,
            "invocations": [{"executionSuccessful": True}],
            "properties": {"image": image.path},
        }],
    }


def render(image: Image, plan: Plan, timeline: Timeline, findings: List[Finding],
           assessment: Assessment, **kwargs) -> str:
    return json.dumps(as_dict(image, findings), indent=2, ensure_ascii=False) + "\n"
