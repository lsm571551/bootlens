"""A single self-contained HTML page: share it with the team or attach to a PR."""

from __future__ import annotations

from typing import List
from xml.sax.saxutils import escape

from .. import __version__
from ..analysis import Plan
from ..assessment import Assessment
from ..checks import RULES
from ..graph import build_graph, to_svg
from ..model import Finding, Image, Timeline

CSS = """
:root{--ink:#1d1e1a;--muted:#6f7068;--line:#e4e4dd;--paper:#fbfbf8;--card:#fff;
--error:#b23a48;--warning:#b7791f;--info:#3d6b99;--ok:#4a7a3a}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);
font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}
main{max-width:1080px;margin:0 auto;padding:40px 28px 80px}
header{display:flex;justify-content:space-between;align-items:flex-start;gap:24px;
border-bottom:1px solid var(--line);padding-bottom:20px;margin-bottom:28px}
h1{font-size:22px;margin:0 0 6px;letter-spacing:-.01em}
h2{font-size:15px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);
margin:38px 0 12px;font-weight:600}
.sub{color:var(--muted);font-size:13px}
.score{display:flex;align-items:center;gap:14px}
.grade{font-size:44px;font-weight:700;line-height:1}
.grade.A{color:var(--ok)}.grade.B{color:#6b8e23}.grade.C{color:var(--warning)}
.grade.D,.grade.F{color:var(--error)}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.card .k{font-size:11px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted)}
.card .v{font-size:22px;font-weight:600;margin-top:2px}
.headline{margin:18px 0 0;padding:14px 16px;border-left:3px solid var(--line);
background:var(--card);border-radius:0 8px 8px 0}
.finding{background:var(--card);border:1px solid var(--line);border-radius:10px;
padding:16px 18px;margin-bottom:12px;border-left:4px solid var(--line)}
.finding.error{border-left-color:var(--error)}
.finding.warning{border-left-color:var(--warning)}
.finding.info{border-left-color:var(--info)}
.finding .top{display:flex;justify-content:space-between;gap:12px;align-items:baseline}
.finding .msg{font-weight:600}
.badge{font-size:10px;letter-spacing:.06em;text-transform:uppercase;padding:2px 7px;
border-radius:99px;border:1px solid currentColor;white-space:nowrap}
.badge.error{color:var(--error)}.badge.warning{color:var(--warning)}.badge.info{color:var(--info)}
.loc{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;color:var(--muted)}
.detail{color:#3c3d37;margin:8px 0 0;font-size:14px}
.hint{margin:10px 0 0;font-size:13px;color:var(--info)}
.rule{font-size:12px;color:var(--muted);margin-top:8px}
pre{background:#f4f4ef;border:1px solid var(--line);border-radius:8px;padding:10px 12px;
overflow-x:auto;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;margin:10px 0 0}
pre .hit{background:#fff3cd;display:block;margin:0 -12px;padding:0 12px}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:7px 10px;border-bottom:1px solid var(--line)}
th{font-weight:600;color:var(--muted);font-size:11px;text-transform:uppercase;letter-spacing:.06em}
td.mono,th.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace}
.stall{color:var(--error)}
.graph{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:8px}
footer{margin-top:48px;border-top:1px solid var(--line);padding-top:16px;color:var(--muted);
font-size:12px}
code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12.5px;
background:#f0f0ea;padding:1px 5px;border-radius:4px}
"""


def _snippet(path: str, line: int, context: int = 2) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return ""
    if not lines:
        return ""
    start = max(1, line - context)
    end = min(len(lines), line + context)
    rows: List[str] = []
    for number in range(start, end + 1):
        text = escape(lines[number - 1])
        if number == line:
            rows.append('<span class="hit">%4d  %s</span>' % (number, text))
        else:
            rows.append("%4d  %s" % (number, text))
    return "<pre>%s</pre>" % "\n".join(rows)


def _target_label(image: Image) -> str:
    for key in ("virtual", "physical"):
        if key in image.attrs:
            return str(image.attrs[key])
    return "unknown"


def render(image: Image, plan: Plan, timeline: Timeline, findings: List[Finding],
           assessment: Assessment, **kwargs) -> str:
    graph = build_graph(plan, timeline)
    svg = to_svg(graph, findings, timeline)
    kernel = next((boot.kernel[0].rsplit("/", 1)[-1] for boot in image.bootfiles
                   if boot.kernel), "\u2014")

    cards = [
        ("Errors", str(assessment.errors)),
        ("Warnings", str(assessment.warnings)),
        ("Notes", str(assessment.infos)),
        ("Script commands", str(len(image.commands))),
        ("Modelled completion", "%.2f s" % assessment.total_seconds),
        ("Image entries", str(len(image.entries))),
    ]
    card_html = "".join(
        '<div class="card"><div class="k">%s</div><div class="v">%s</div></div>' % (k, escape(v))
        for k, v in cards)

    finding_html: List[str] = []
    for finding in findings:
        rule = RULES.get(finding.rule)
        title = rule.title if rule else finding.rule
        source = _snippet(finding.source, finding.line)
        reference = ('<div class="rule">Rule %s · %s · '
                     '<a href="%s">QNX SDP 8.0 reference</a></div>'
                     % (escape(finding.rule), escape(title), escape(rule.reference))
                     if rule else "")
        finding_html.append(
            '<article class="finding %s">'
            '<div class="top"><span class="msg">%s</span>'
            '<span class="badge %s">%s</span></div>'
            '<div class="loc">%s:%d</div>'
            '%s%s%s%s'
            "</article>" % (
                finding.severity, escape(finding.message), finding.severity,
                escape(finding.severity),
                escape(finding.source), finding.line,
                ('<p class="detail">%s</p>' % escape(finding.detail)) if finding.detail else "",
                ('<p class="hint">%s</p>' % escape(finding.hint)) if finding.hint else "",
                source, reference))

    if not findings:
        finding_html.append('<p class="detail">No findings. Every rule passed under this policy.</p>')

    rows: List[str] = []
    for step in timeline.steps:
        stall = step.get("stall") or {}
        rows.append(
            "<tr><td class='mono'>%d</td><td class='mono'>%.2f</td>"
            "<td class='mono'>%.2f</td><td class='mono'>%s</td>"
            "<td>%s%s</td></tr>" % (
                int(step["index"]), float(step.get("start", 0.0)),
                float(step.get("end", 0.0)), escape(str(step.get("command", ""))),
                "background" if step.get("background") else "foreground",
                (" <span class='stall'>+%.1fs stall: %s</span>"
                 % (float(stall.get("seconds", 0)), escape(str(stall.get("reason", "")))))
                if stall else ""))

    entry_rows = "".join(
        "<tr><td class='mono'>%s</td><td>%s</td><td class='mono'>%d</td></tr>"
        % (escape(entry.target), escape(entry.kind), entry.line)
        for entry in image.entries[:40])

    references = sorted({RULES[finding.rule].reference for finding in findings
                         if finding.rule in RULES})

    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>BootLens report — %(image)s</title>
<style>%(css)s</style></head>
<body><main>
<header>
  <div>
    <h1>BootLens <span class="sub">QNX&nbsp;8.0 boot audit</span></h1>
    <div class="sub">%(image)s</div>
    <div class="sub">target %(target)s · kernel %(kernel)s · prefix /%(prefix)s ·
      %(scripts)d script file(s)</div>
  </div>
  <div class="score">
    <div class="grade %(grade)s">%(grade)s</div>
    <div><div class="sub">score</div><div class="grade %(grade)s" style="font-size:26px">%(score)d</div></div>
  </div>
</header>

<div class="headline">%(headline)s</div>

<h2>At a glance</h2>
<div class="cards">%(cards)s</div>

<h2>Boot sequence</h2>
<div class="graph">%(svg)s</div>

<h2>Findings (%(count)d)</h2>
%(findings)s

<h2>Modelled timeline</h2>
<table><thead><tr><th>#</th><th>start</th><th>end</th><th>command</th><th>mode</th></tr></thead>
<tbody>%(rows)s</tbody></table>
<p class="sub">Times come from documented script semantics (waitfor/reopen timing, priority-10
script thread) plus the latencies in the policy file. This is a model for comparing designs, not
a measurement from the target.</p>

<h2>Image contents (first 40)</h2>
<table><thead><tr><th>target</th><th>kind</th><th>line</th></tr></thead>
<tbody>%(entries)s</tbody></table>

<footer>
Generated by BootLens %(version)s · %(count)d finding(s).
%(references)s
</footer>
</main></body></html>
""" % {
        "css": CSS,
        "image": escape(image.path),
        "target": escape(_target_label(image)),
        "kernel": escape(kernel),
        "prefix": escape(image.prefix),
        "scripts": len(image.scripts),
        "grade": assessment.grade,
        "score": assessment.score,
        "headline": escape(assessment.headline),
        "cards": card_html,
        "svg": svg,
        "count": len(findings),
        "findings": "\n".join(finding_html),
        "rows": "".join(rows),
        "entries": entry_rows,
        "version": __version__,
        "references": ("References: " + ", ".join(
            '<a href="%s">%s</a>' % (escape(url), escape(url.rsplit("/topic/", 1)[-1]))
            for url in references)) if references else "",
    }
