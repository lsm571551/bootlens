#!/usr/bin/env python3
"""Regenerate docs/CHECKS.md from the rule catalogue.

Run from the repository root:  python scripts/gen_checks_doc.py
"""

from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from bootlens.checks import RULES  # noqa: E402

CATEGORY_TITLES = {
    "bootstrap": "Bootstrap file",
    "script": "Startup script",
    "priority": "Priorities and CPU affinity",
    "image": "Image composition",
}


def main() -> int:
    lines = []
    lines.append("# Rule catalogue\n")
    lines.append("Generated from `src/bootlens/checks.py` — run "
                 "`python scripts/gen_checks_doc.py` after changing a rule.\n")
    lines.append("| Code | Severity | Category | Title |")
    lines.append("| --- | --- | --- | --- |")
    for code in sorted(RULES):
        rule = RULES[code]
        lines.append("| %s | %s | %s | %s |"
                     % (rule.code, rule.severity, rule.category, rule.title))
    lines.append("")

    for category, title in CATEGORY_TITLES.items():
        rules = [RULES[code] for code in sorted(RULES) if RULES[code].category == category]
        if not rules:
            continue
        lines.append("## %s\n" % title)
        for rule in rules:
            lines.append("### %s — %s\n" % (rule.code, rule.title))
            lines.append("Default severity: **%s**\n" % rule.severity)
            lines.append(rule.rationale + "\n")
            lines.append("QNX SDP 8.0 reference: <%s>\n" % rule.reference)

    path = os.path.join(ROOT, "docs", "CHECKS.md")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines).rstrip() + "\n")
    print("wrote %s (%d rules)" % (path, len(RULES)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
