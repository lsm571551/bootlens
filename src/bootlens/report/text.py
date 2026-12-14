"""Humans read this one first."""

from __future__ import annotations

import os
from typing import List

from ..analysis import Plan
from ..assessment import Assessment
from ..checks import RULES
from ..model import Finding, Image, Timeline

_ANSI = {
    "reset": "\033[0m", "bold": "\033[1m", "dim": "\033[2m",
    "red": "\033[31m", "yellow": "\033[33m", "blue": "\033[34m", "green": "\033[32m",
}
_SEVERITY_STYLE = {"error": "red", "warning": "yellow", "info": "blue"}


class _Paint:
    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled and os.environ.get("NO_COLOR") is None

    def __call__(self, text: str, style: str) -> str:
        if not self.enabled:
            return text
        return _ANSI.get(style, "") + text + _ANSI["reset"]


def render(image: Image, plan: Plan, timeline: Timeline, findings: List[Finding],
           assessment: Assessment, color: bool = True, **_ignored) -> str:
    paint = _Paint(color)
    out: List[str] = []

    target = "unknown"
    for key, label in (("virtual", "virtual"), ("physical", "physical")):
        if key in image.attrs:
            target = str(image.attrs[key])
            break
    kernel = next((boot.kernel[0].rsplit("/", 1)[-1] for boot in image.bootfiles
                   if boot.kernel), "\u2014")
    out.append(paint("BootLens", "bold") + paint("  QNX 8.0 boot audit", "dim"))
    out.append("  image      %s" % image.path)
    out.append("  target     %s   kernel %s   prefix /%s" % (target, kernel, image.prefix))
    out.append("  script     %d command(s) in %d file(s)"
               % (len(image.commands), len(image.scripts)))
    out.append("")

    score_colour = "green" if assessment.score >= 90 else (
        "yellow" if assessment.score >= 60 else "red")
    bar = "#" * int(round(assessment.score / 5.0))
    out.append("  %s %s  %s" % (
        paint("%3d" % assessment.score, score_colour),
        paint("[" + bar.ljust(20, ".") + "]", "dim"),
        assessment.headline))
    out.append("  %d error(s), %d warning(s), %d note(s) | %s"
               % (assessment.errors, assessment.warnings, assessment.infos,
                  (
                      "script stops at %.2f s (never completes)" % assessment.total_seconds
                      if assessment.halted else
                      "modelled script completion %.2f s%s" % (
                          assessment.total_seconds,
                          "" if assessment.budget_seconds is None
                          else " (budget %.2f s)" % assessment.budget_seconds)
                  )))
    out.append("")

    if timeline.halted and timeline.halted_at:
        out.append(paint("  Script stops here:", "red"))
        out.append("    %s   %s:%d" % (timeline.halted_at.get("command", ""),
                                      timeline.halted_at.get("source", ""),
                                      timeline.halted_at.get("line", 0)))
        out.append("")

    if findings:
        out.append(paint("  Findings", "bold"))
        for finding in findings:
            rule = RULES.get(finding.rule)
            title = rule.title if rule else finding.rule
            tag = paint("[%s %s]" % (finding.severity.upper(), finding.rule),
                        _SEVERITY_STYLE.get(finding.severity, "dim"))
            out.append("  %s %s" % (tag, finding.message))
            out.append("      %s:%d   %s" % (finding.source, finding.line, paint(title, "dim")))
            if finding.detail:
                for line in _wrap(finding.detail, 92):
                    out.append("      " + paint(line, "dim"))
            if finding.hint:
                out.append("      " + paint("hint: " + finding.hint, "blue"))
            out.append("")
    else:
        out.append(paint("  No findings. The image passes every rule in this policy.", "green"))
        out.append("")

    if timeline.ready:
        out.append(paint("  Modelled readiness", "bold")
                   + paint("  (documented script semantics + policy latencies; not a measurement)", "dim"))
        for event in sorted(timeline.ready, key=lambda item: item.at)[:12]:
            out.append("    %6.2fs  %-22s by %s" % (event.at, event.path, event.by))
        if len(timeline.ready) > 12:
            out.append("    ... %d more" % (len(timeline.ready) - 12))
        out.append("")

    if image.diagnostics:
        out.append(paint("  Parser notes", "bold"))
        for diagnostic in image.diagnostics:
            out.append("    %s:%d  %s" % (diagnostic.source, diagnostic.line, diagnostic.message))
        out.append("")

    out.append(paint("  BootLens reads the buildfile statically; it does not build the image.", "dim"))
    out.append(paint("  Refs: mkifs, The script file, Priority range (QNX SDP 8.0 docs).", "dim"))
    return "\n".join(out)


def _wrap(text: str, width: int) -> List[str]:
    words = text.split()
    lines: List[str] = []
    current = ""
    for word in words:
        if len(current) + len(word) + 1 > width:
            lines.append(current)
            current = word
        else:
            current = (current + " " + word).strip()
    if current:
        lines.append(current)
    return lines
