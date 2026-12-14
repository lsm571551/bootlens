"""Dependency graph rendering: Graphviz DOT and dependency-free SVG.

The graph is the part of a boot image nobody can see in the buildfile: which
driver publishes a path, which command waits for it, and which command reads it
without waiting.  Edges come from the documented publish/consume relationship,
so the picture is checkable rather than decorative.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional
from xml.sax.saxutils import escape

from .analysis import Plan
from .model import Finding, Timeline


@dataclass
class Node:
    ordinal: int
    label: str
    kind: str
    line: int
    source: str
    background: bool = False
    pri: Optional[int] = None
    publishes: List[str] = field(default_factory=list)
    wait: Optional[str] = None
    start: float = 0.0
    end: float = 0.0


@dataclass
class Edge:
    source: int
    target: int
    path: str
    kind: str  # wait | consume


@dataclass
class Graph:
    nodes: List[Node] = field(default_factory=list)
    edges: List[Edge] = field(default_factory=list)


def build_graph(plan: Plan, timeline: Optional[Timeline] = None) -> Graph:
    graph = Graph()
    starts: Dict[int, float] = {}
    ends: Dict[int, float] = {}
    if timeline is not None:
        for step in timeline.steps:
            starts[int(step["index"])] = float(step.get("start", 0.0))
            ends[int(step["index"])] = float(step.get("end", 0.0))

    for step in plan.steps:
        if step.kind == "env":
            continue
        label = step.label
        if step.wait_path:
            label = "%s %s" % (step.command.internal, step.wait_path)
        node = Node(
            ordinal=step.ordinal,
            label=label,
            kind=step.kind,
            line=step.command.line,
            source=step.command.source,
            background=step.command.background,
            pri=step.command.modifiers.pri,
            publishes=[resource.path for resource in step.resources],
            wait=step.wait_path,
            start=starts.get(step.ordinal, 0.0),
            end=ends.get(step.ordinal, 0.0),
        )
        graph.nodes.append(node)

    for step in plan.steps:
        if step.wait_path:
            publisher = plan.publisher_for(step.wait_path)
            if publisher is not None:
                graph.edges.append(Edge(publisher.ordinal, step.ordinal,
                                        step.wait_path, "wait"))
            continue
        if step.kind != "launch":
            continue
        for path in step.consumes:
            publisher = plan.publisher_for(path)
            if publisher is not None and publisher.ordinal != step.ordinal:
                graph.edges.append(Edge(publisher.ordinal, step.ordinal, path, "consume"))
    return graph


_SEVERITY_COLOUR = {"error": "#d1495b", "warning": "#e09f3e", "info": "#4f7cac"}


def _severity_by_line(findings: List[Finding]) -> Dict[tuple, str]:
    out: Dict[tuple, str] = {}
    for finding in findings:
        key = (finding.source, finding.line)
        current = out.get(key)
        order = {"error": 0, "warning": 1, "info": 2}
        if current is None or order.get(finding.severity, 3) < order.get(current, 3):
            out[key] = finding.severity
    return out


def to_dot(graph: Graph, title: str = "boot image") -> str:
    lines = ['digraph bootlens {', '  rankdir=TB;',
             '  graph [fontname="Helvetica", label="%s", labelloc=t];' % escape(title),
             '  node [fontname="Helvetica", shape=box, style="rounded,filled", '
             'fillcolor="#f7f7f5", color="#c9c9c4"];',
             '  edge [fontname="Helvetica", fontsize=9, color="#7a7a75"];']
    for node in graph.nodes:
        colour = "#f7f7f5"
        if node.kind == "internal":
            colour = "#eef3f8"
        elif node.background:
            colour = "#eef7ee"
        shape = "box"
        label = "%s\\nline %d" % (node.label, node.line)
        if node.publishes:
            label += "\\npublishes " + ", ".join(node.publishes)
        if node.pri is not None:
            label += "  [pri=%d]" % node.pri
        lines.append('  n%d [label="%s", fillcolor="%s", shape=%s];'
                     % (node.ordinal, escape(label), colour, shape))
    for edge in graph.edges:
        style = "solid" if edge.kind == "wait" else "dashed"
        colour = "#4f7cac" if edge.kind == "wait" else "#d1495b"
        lines.append('  n%d -> n%d [label="%s", style=%s, color="%s"];'
                     % (edge.source, edge.target, escape(edge.path), style, colour))
    lines.append("}")
    return "\n".join(lines) + "\n"


def to_svg(graph: Graph, findings: Optional[List[Finding]] = None,
           timeline: Optional[Timeline] = None) -> str:
    findings = findings or []
    severity = _severity_by_line(findings)
    row_height = 34
    top = 64
    label_width = 250
    width = 980
    height = top + max(len(graph.nodes), 1) * row_height + 26
    total = max((node.end for node in graph.nodes), default=1.0) or 1.0
    plot_left = label_width + 16
    plot_width = width - plot_left - 28

    def x_for(seconds: float) -> float:
        return plot_left + max(0.0, min(1.0, seconds / total)) * plot_width

    rows: Dict[int, float] = {}
    for index, node in enumerate(graph.nodes):
        rows[node.ordinal] = top + index * row_height

    parts: List[str] = []
    parts.append('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" '
                 'width="100%%" role="img" aria-label="Boot sequence graph">' % (width, height))
    parts.append('<style>'
                 'text{font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif}'
                 '.muted{fill:#77786f;font-size:10px}'
                 '.label{fill:#24251f;font-size:12px}'
                 '.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:11px}'
                 '</style>')
    parts.append('<rect width="%d" height="%d" fill="#ffffff"/>' % (width, height))
    parts.append('<text x="16" y="26" class="label" font-size="14" font-weight="600">'
                 'Boot sequence: publish / consume</text>')
    parts.append('<text x="16" y="44" class="muted">'
                 'solid = waitfor synchronised, dashed red = read without waiting</text>')

    # time grid
    for tick in range(0, 5):
        seconds = total * tick / 4.0
        x = x_for(seconds)
        parts.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="#e7e7e2"/>'
                     % (x, top - 8, x, height - 18))
        parts.append('<text x="%.1f" y="%d" class="muted" text-anchor="middle">%.2fs</text>'
                     % (x, height - 6, seconds))

    for node in graph.nodes:
        y = rows[node.ordinal]
        severity_name = severity.get((node.source, node.line))
        if severity_name:
            parts.append('<rect x="6" y="%.1f" width="4" height="%d" rx="2" fill="%s"/>'
                         % (y - 12, row_height - 8, _SEVERITY_COLOUR[severity_name]))
        label = node.label
        if len(label) > 30:
            label = label[:29] + "\u2026"
        suffix = " [pri=%d]" % node.pri if node.pri is not None else ""
        parts.append('<text x="16" y="%.1f" class="mono">%s%s</text>'
                     % (y - 1, escape(label), escape(suffix)))
        parts.append('<text x="16" y="%.1f" class="muted">line %d%s</text>'
                     % (y + 11, node.line, "" if node.background else " · foreground"))
        bar_start = x_for(node.start)
        bar_end = max(x_for(node.end), bar_start + 3)
        colour = "#4f7cac" if node.kind == "internal" else "#7fa650"
        if not node.background and node.kind == "launch":
            colour = "#8a8a83"
        parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="10" rx="5" fill="%s" '
                     'opacity="0.85"/>' % (bar_start, y - 8, bar_end - bar_start, colour))
        if node.publishes:
            parts.append('<text x="%.1f" y="%.1f" class="muted">%s</text>'
                         % (bar_end + 6, y - 1, escape(", ".join(node.publishes))))

    for edge in graph.edges:
        source_y = rows.get(edge.source)
        target_y = rows.get(edge.target)
        if source_y is None or target_y is None:
            continue
        source_node = next(node for node in graph.nodes if node.ordinal == edge.source)
        target_node = next(node for node in graph.nodes if node.ordinal == edge.target)
        x1 = x_for(source_node.end)
        x2 = x_for(target_node.start)
        if edge.kind == "wait":
            colour, dash, opacity = "#4f7cac", "", 0.9
        else:
            colour, dash, opacity = "#d1495b", ' stroke-dasharray="4 3"', 0.75
        mid = (source_y + target_y) / 2.0
        parts.append('<path d="M %.1f %.1f C %.1f %.1f, %.1f %.1f, %.1f %.1f" fill="none" '
                     'stroke="%s" stroke-width="1.4"%s opacity="%s"/>'
                     % (x1, source_y - 4, x1 + 30, mid, x2 - 30, mid, x2, target_y - 4,
                        colour, dash, opacity))
        parts.append('<text x="%.1f" y="%.1f" class="muted" text-anchor="middle" fill="%s">%s</text>'
                     % ((x1 + x2) / 2.0, mid - 3, colour, escape(edge.path)))

    parts.append("</svg>")
    return "".join(parts)
