"""``bootlens fix``: the two repairs the QNX documentation makes mechanical.

* add ``waitfor <path>`` before a command that reads a device a background
  driver publishes, and
* append ``&`` to a resource manager that is keeping the script hostage.

Everything else BootLens reports is a design decision and is left to a human.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass
from typing import Dict, List, Tuple

from .buildfile import strip_comment
from .model import Finding


@dataclass
class Patch:
    source: str
    line: int
    action: str
    payload: Dict[str, object]
    rule: str

    @property
    def key(self) -> Tuple[str, int, str, str]:
        return (self.source, self.line, self.action, str(self.payload.get("path", "")))


def collect(findings: List[Finding]) -> List[Patch]:
    patches: List[Patch] = []
    seen: Dict[Tuple[str, int, str, str], Patch] = {}
    for finding in findings:
        fix = finding.data.get("fix") if finding.data else None
        if not isinstance(fix, dict):
            continue
        patch = Patch(source=str(fix.get("source", finding.source)),
                      line=int(fix.get("line", finding.line)),
                      action=str(fix.get("action", "")),
                      payload=fix, rule=finding.rule)
        if patch.action not in ("insert_waitfor", "background"):
            continue
        if patch.key in seen:
            continue
        seen[patch.key] = patch
        patches.append(patch)
    patches.sort(key=lambda item: (item.source, -item.line))
    return patches


def _indent_of(line: str) -> str:
    return line[: len(line) - len(line.lstrip())]


def _insert_waitfor(lines: List[str], patch: Patch) -> bool:
    path = str(patch.payload.get("path", ""))
    index = patch.line - 1
    if index < 0 or index >= len(lines) or not path:
        return False
    # Already waiting for it right above? Then nothing to do.
    for back in range(1, 3):
        if index - back >= 0:
            previous = strip_comment(lines[index - back]).strip()
            if previous == "waitfor %s" % path:
                return False
    indent = _indent_of(lines[index])
    lines.insert(index, "%swaitfor %s\n" % (indent, path))
    return True


def _background(lines: List[str], patch: Patch) -> bool:
    index = patch.line - 1
    if index < 0 or index >= len(lines):
        return False
    original = lines[index]
    code = strip_comment(original)
    if code.strip().endswith("&"):
        return False
    comment = original[len(code):]
    body = code.rstrip()
    newline = "\n" if original.endswith("\n") else ""
    lines[index] = body + " &" + comment.rstrip("\n") + newline
    return True


def apply_patches(patches: List[Patch]) -> Tuple[Dict[str, List[str]], List[str]]:
    """Apply patches in memory.

    Returns ``(patched_files, skipped_messages)`` where ``patched_files`` maps a
    file path to the new lines (only files that actually changed).
    """
    by_file: Dict[str, List[Patch]] = {}
    for patch in patches:
        by_file.setdefault(patch.source, []).append(patch)

    changed: Dict[str, List[str]] = {}
    problems: List[str] = []
    for source, items in by_file.items():
        try:
            with open(source, "r", encoding="utf-8") as handle:
                lines = handle.readlines()
        except OSError as error:
            problems.append("cannot read %s: %s" % (source, error))
            continue
        original = list(lines)
        # Apply bottom-up so earlier line numbers stay valid.
        for patch in sorted(items, key=lambda item: -item.line):
            ok = (_insert_waitfor if patch.action == "insert_waitfor"
                  else _background)(lines, patch)
            if not ok:
                problems.append("skipped %s at %s:%d" % (patch.action, source, patch.line))
        if lines != original:
            changed[source] = lines
    return changed, problems


def render_diff(changed: Dict[str, List[str]]) -> str:
    out: List[str] = []
    for source in sorted(changed):
        with open(source, "r", encoding="utf-8") as handle:
            before = handle.readlines()
        diff = difflib.unified_diff(before, changed[source],
                                    fromfile="a/%s" % source, tofile="b/%s" % source)
        out.extend(diff)
        if out and not out[-1].endswith("\n"):
            out.append("\n")
    return "".join(out)


def write(changed: Dict[str, List[str]]) -> List[str]:
    written: List[str] = []
    for source, lines in changed.items():
        with open(source, "w", encoding="utf-8") as handle:
            handle.writelines(lines)
        written.append(source)
    return written
