"""Command line interface: audit, graph, fix, rules, scan."""

from __future__ import annotations

import argparse
import os
import sys
from typing import List, Optional, Tuple

from . import __version__, buildfile as buildfile_mod, checks, fix as fix_mod, qnx
from .analysis import build_plan, simulate
from .assessment import Assessment
from .buildfile import BuildfileError
from .model import Image
from .policy import Policy, PolicyError
from .report import render

PROG = "bootlens"


def _discover_policy(target: str) -> Optional[str]:
    directory = target if os.path.isdir(target) else os.path.dirname(target) or "."
    for name in ("bootlens.toml", "bootlens.json", ".bootlens.toml"):
        candidate = os.path.join(directory, name)
        if os.path.isfile(candidate):
            return candidate
    return None


def _prepare(target: str, policy_path: Optional[str]) -> Tuple[Image, object, object, list, Assessment, Policy]:
    path = policy_path or _discover_policy(target)
    policy = Policy.load(path)
    image = buildfile_mod.load(target)
    plan = build_plan(image, policy, qnx.Knowledge(extra=policy.resources))
    timeline = simulate(plan)
    findings = checks.run_checks(checks.Context(image=image, plan=plan,
                                                timeline=timeline, policy=policy))
    assessment = Assessment.compute(findings, timeline, policy)
    return image, plan, timeline, findings, assessment, policy


def _write_output(text: str, output: Optional[str]) -> None:
    if output:
        directory = os.path.dirname(output)
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(output, "w", encoding="utf-8") as handle:
            handle.write(text)
        print("wrote %s" % output, file=sys.stderr)
    else:
        sys.stdout.write(text)


def cmd_audit(args: argparse.Namespace) -> int:
    try:
        image, plan, timeline, findings, assessment, policy = _prepare(args.target, args.policy)
    except (BuildfileError, PolicyError) as error:
        print("%s: %s" % (PROG, error), file=sys.stderr)
        return 2
    if args.fail_on:
        policy.fail_on = args.fail_on
    color = sys.stdout.isatty() and not args.no_color
    text = render(args.format, image, plan, timeline, findings, assessment, color=color)
    _write_output(text, args.output)
    if args.fail_on == "none":
        return 0
    return 1 if policy.fails(findings) else 0


def cmd_graph(args: argparse.Namespace) -> int:
    from .graph import build_graph, to_dot, to_svg

    try:
        image, plan, timeline, findings, _assessment, _policy = _prepare(args.target, args.policy)
    except (BuildfileError, PolicyError) as error:
        print("%s: %s" % (PROG, error), file=sys.stderr)
        return 2
    graph = build_graph(plan, timeline)
    if args.format == "dot":
        output = to_dot(graph, title=image.path)
    else:
        output = to_svg(graph, findings, timeline)
    _write_output(output, args.output)
    return 0


def cmd_fix(args: argparse.Namespace) -> int:
    try:
        _image, _plan, _timeline, findings, _assessment, _policy = _prepare(args.target, args.policy)
    except (BuildfileError, PolicyError) as error:
        print("%s: %s" % (PROG, error), file=sys.stderr)
        return 2
    patches = fix_mod.collect(findings)
    if not patches:
        print("bootlens: nothing to fix automatically", file=sys.stderr)
        return 0
    changed, problems = fix_mod.apply_patches(patches)
    for problem in problems:
        print("bootlens: %s" % problem, file=sys.stderr)
    if args.check:
        print("bootlens: %d automatic fix(es) available" % len(patches), file=sys.stderr)
        return 1
    diff = fix_mod.render_diff(changed)
    if args.write:
        written = fix_mod.write(changed)
        for path in written:
            print("bootlens: patched %s" % path, file=sys.stderr)
        if args.show_diff and diff:
            sys.stdout.write(diff)
    else:
        sys.stdout.write(diff or "(no changes)\n")
    return 0


def cmd_rules(args: argparse.Namespace) -> int:
    if args.code:
        rule = checks.RULES.get(args.code.upper())
        if rule is None:
            print("bootlens: unknown rule %r" % args.code, file=sys.stderr)
            return 2
        print("%s  %s  [%s]" % (rule.code, rule.title, rule.severity))
        print()
        print(_wrap(rule.rationale))
        print()
        print("reference: %s" % rule.reference)
        return 0
    print("%-7s %-8s %-11s %s" % ("CODE", "SEVERITY", "CATEGORY", "TITLE"))
    for code in sorted(checks.RULES):
        rule = checks.RULES[code]
        print("%-7s %-8s %-11s %s" % (rule.code, rule.severity, rule.category, rule.title))
    print()
    print("%d rules. Use 'bootlens rules <code>' for the reason and the QNX manual page."
          % len(checks.RULES))
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    if not os.path.isdir(args.directory):
        print("bootlens: not a directory: %s" % args.directory, file=sys.stderr)
        return 2
    targets = list(buildfile_mod.iter_buildfiles(args.directory))
    if not targets:
        print("bootlens: no *.build files under %s" % args.directory, file=sys.stderr)
        return 2
    rows = []
    worst = 0
    for path in targets:
        try:
            image, plan, timeline, findings, assessment, policy = _prepare(path, args.policy)
        except (BuildfileError, PolicyError) as error:
            rows.append({"image": path, "error": str(error)})
            continue
        worst = max(worst, assessment.score and 0)
        rows.append({
            "image": path,
            "score": assessment.score,
            "grade": assessment.grade,
            "errors": assessment.errors,
            "warnings": assessment.warnings,
            "halted": assessment.halted,
            "headline": assessment.headline,
            "fails": policy.fails(findings),
        })
        if policy.fails(findings):
            worst = max(worst, 1)
    if args.format == "json":
        import json
        print(json.dumps(rows, indent=2, ensure_ascii=False))
    else:
        print("%-4s %-40s %-9s %s" % ("GRADE", "IMAGE", "FINDINGS", "VERDICT"))
        ordered = sorted(
            rows,
            key=lambda row: (0 if row.get("fails") else 1, row.get("score", 100),
                             row["image"]))
        for row in ordered:
            if "error" in row:
                print("  ?    %-40s %-9s %s" % (os.path.basename(row["image"]), "-",
                                               row["error"]))
                continue
            print("  %-4s %-40s %de %2dw   %s" % (
                row["grade"], os.path.basename(row["image"]), row["errors"],
                row["warnings"], row["headline"]))
    return 1 if worst else 0


def _wrap(text: str, width: int = 92) -> str:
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
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Static boot-sequence auditor for QNX SDP 8.0 mkifs images.")
    parser.add_argument("--version", action="version", version="%(prog)s " + __version__)
    sub = parser.add_subparsers(dest="command")

    audit = sub.add_parser("audit", help="audit a buildfile or a directory")
    audit.add_argument("target", help="buildfile, or directory containing one")
    audit.add_argument("-f", "--format", default="text",
                       choices=["text", "json", "sarif", "html"])
    audit.add_argument("-o", "--output", help="write the report here instead of stdout")
    audit.add_argument("--policy", help="policy file (TOML or JSON)")
    audit.add_argument("--fail-on", choices=["error", "warning", "info", "none"],
                       help="exit 1 when a finding at this level exists")
    audit.add_argument("--no-color", action="store_true")
    audit.set_defaults(func=cmd_audit)

    graph = sub.add_parser("graph", help="render the publish/consume graph")
    graph.add_argument("target")
    graph.add_argument("-f", "--format", default="dot", choices=["dot", "svg"])
    graph.add_argument("-o", "--output")
    graph.add_argument("--policy")
    graph.set_defaults(func=cmd_graph)

    fixer = sub.add_parser("fix", help="apply the mechanical fixes (waitfor, background '&')")
    fixer.add_argument("target")
    fixer.add_argument("--write", action="store_true", help="edit the buildfile in place")
    fixer.add_argument("--check", action="store_true", help="exit 1 if a fix is available")
    fixer.add_argument("--show-diff", action="store_true", help="print the diff after writing")
    fixer.add_argument("--policy")
    fixer.set_defaults(func=cmd_fix)

    rules = sub.add_parser("rules", help="list rules or explain one")
    rules.add_argument("code", nargs="?")
    rules.set_defaults(func=cmd_rules)

    scan = sub.add_parser("scan", help="audit every buildfile under a directory")
    scan.add_argument("directory")
    scan.add_argument("-f", "--format", default="text", choices=["text", "json"])
    scan.add_argument("--policy")
    scan.set_defaults(func=cmd_scan)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 2
    return int(args.func(args))
