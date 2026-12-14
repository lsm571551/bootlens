"""Data model shared by the BootLens parser, analyser and reporters.

Everything here is deliberately plain: no third-party dependencies, no I/O.
The model mirrors the pieces of a QNX SDP 8.0 OS image buildfile that matter
for boot determinism: image entries, the bootstrap file, and startup scripts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

SEVERITIES = ("error", "warning", "info")
SEVERITY_RANK = {"error": 3, "warning": 2, "info": 1}


@dataclass
class Diagnostic:
    """A buildfile problem found while parsing (not a lint rule)."""

    source: str
    line: int
    message: str

    def as_dict(self) -> Dict[str, Any]:
        return {"source": self.source, "line": self.line, "message": self.message}


@dataclass
class Entry:
    """One file-system object that mkifs puts into the image."""

    target: str  # absolute path inside the image (prefix applied)
    raw_target: str  # target exactly as written in the buildfile
    kind: str  # file | inline | link | dir | fifo
    attrs: Dict[str, Any] = field(default_factory=dict)
    booleans: Dict[str, bool] = field(default_factory=dict)
    host: Optional[str] = None
    content: Optional[str] = None
    link_target: Optional[str] = None
    line: int = 1
    source: str = ""
    is_script: bool = False
    is_bootfile: bool = False

    @property
    def name(self) -> str:
        return self.target.rsplit("/", 1)[-1]

    def as_dict(self) -> Dict[str, Any]:
        return {
            "target": self.target,
            "kind": self.kind,
            "host": self.host,
            "line": self.line,
            "script": self.is_script,
            "bootfile": self.is_bootfile,
            "attrs": self.attrs,
            "booleans": self.booleans,
        }


@dataclass
class Modifier:
    """A script-file modifier list, e.g. ``[pri=20f +session]``."""

    pri: Optional[int] = None
    policy: Optional[str] = None  # f (FIFO), r (round-robin), o (other)
    cpu: Optional[Any] = None  # int, or "*"
    session: bool = False
    critical: bool = False
    external: bool = False
    argv0: Optional[str] = None

    def merged_with(self, later: "Modifier") -> "Modifier":
        """Later modifiers override earlier (sticky) ones, per mkifs rules."""
        out = Modifier(
            pri=self.pri,
            policy=self.policy,
            cpu=self.cpu,
            session=self.session,
            critical=self.critical,
            external=self.external,
            argv0=self.argv0,
        )
        for key in ("pri", "policy", "cpu", "argv0"):
            value = getattr(later, key)
            if value is not None:
                setattr(out, key, value)
        for key in ("session", "critical", "external"):
            if getattr(later, key):
                setattr(out, key, True)
        return out

    def as_dict(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {}
        if self.pri is not None:
            data["pri"] = self.pri
        if self.policy:
            data["policy"] = self.policy
        if self.cpu is not None:
            data["cpu"] = self.cpu
        for key in ("session", "critical", "external"):
            if getattr(self, key):
                data[key] = True
        if self.argv0:
            data["argv0"] = self.argv0
        return data


@dataclass
class Command:
    """One interpreted line of a startup script."""

    index: int
    raw: str
    source: str
    line: int
    argv: List[str] = field(default_factory=list)
    modifiers: Modifier = field(default_factory=Modifier)
    background: bool = False
    internal: Optional[str] = None
    env_assignment: Optional[str] = None
    script_name: str = ""

    @property
    def name(self) -> str:
        if self.argv:
            return self.argv[0]
        return self.env_assignment or ""

    @property
    def is_launch(self) -> bool:
        return bool(self.argv) and self.internal is None


@dataclass
class ScriptFile:
    name: str
    entry: Entry
    commands: List[Command] = field(default_factory=list)


@dataclass
class Bootfile:
    """The bootstrap inline file: startup program, env, kernel."""

    entry: Entry
    startup: Optional[List[str]] = None
    kernel: Optional[List[str]] = None
    env: Dict[str, str] = field(default_factory=dict)
    commands: List[List[str]] = field(default_factory=list)


@dataclass
class Image:
    path: str
    entries: List[Entry] = field(default_factory=list)
    scripts: List[ScriptFile] = field(default_factory=list)
    bootfiles: List[Bootfile] = field(default_factory=list)
    attrs: Dict[str, Any] = field(default_factory=dict)
    prefix: str = "proc/boot"
    mount: str = "/"
    diagnostics: List[Diagnostic] = field(default_factory=list)

    @property
    def commands(self) -> List[Command]:
        out: List[Command] = []
        for script in self.scripts:
            out.extend(script.commands)
        return out

    def entries_by_target(self) -> Dict[str, Entry]:
        return {entry.target: entry for entry in self.entries}

    def payload_entries(self) -> List[Entry]:
        """Entries other than the bootstrap files themselves."""
        return [entry for entry in self.entries if not entry.is_bootfile]

    def image_paths(self) -> List[str]:
        return [entry.target for entry in self.entries]


@dataclass
class Finding:
    rule: str
    severity: str
    message: str
    source: str
    line: int
    detail: str = ""
    hint: str = ""
    column: int = 1
    data: Dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "message": self.message,
            "detail": self.detail,
            "hint": self.hint,
            "location": {"file": self.source, "line": self.line, "column": self.column},
            "data": self.data,
        }


@dataclass
class ReadyEvent:
    """When (in modelled seconds) a resource manager answers on a path."""

    index: int
    path: str
    at: float
    by: str
    source: str
    line: int

    def as_dict(self) -> Dict[str, Any]:
        return {
            "index": self.index,
            "path": self.path,
            "at": round(self.at, 3),
            "by": self.by,
            "source": self.source,
            "line": self.line,
        }


@dataclass
class Timeline:
    """Modelled boot timeline.  Numbers are estimates from documented
    semantics plus policy-supplied latencies, never measurements."""

    steps: List[Dict[str, Any]] = field(default_factory=list)
    ready: List[ReadyEvent] = field(default_factory=list)
    total: float = 0.0
    halted: bool = False
    halted_at: Optional[Dict[str, Any]] = None
    stalls: List[Dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "total_seconds": round(self.total, 3),
            "halted": self.halted,
            "halted_at": self.halted_at,
            "steps": self.steps,
            "ready": [event.as_dict() for event in self.ready],
            "stalls": self.stalls,
        }
