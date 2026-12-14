"""Reporters: the same findings as text, JSON, SARIF or a standalone HTML page."""

from __future__ import annotations

from typing import List

from ..analysis import Plan
from ..assessment import Assessment
from ..model import Finding, Image, Timeline
from . import html, json_report, sarif, text

FORMATS = {
    "text": text.render,
    "json": json_report.render,
    "sarif": sarif.render,
    "html": html.render,
}


def render(fmt: str, image: Image, plan: Plan, timeline: Timeline,
           findings: List[Finding], assessment: Assessment, color: bool = True) -> str:
    if fmt not in FORMATS:
        raise ValueError("unknown format %r (choose from %s)" % (fmt, ", ".join(FORMATS)))
    return FORMATS[fmt](image, plan, timeline, findings, assessment, color=color)
