"""Turn a parsed image into an execution plan and a modelled boot timeline.

Two ideas drive this module:

1. **Publish / consume graph.**  A QNX startup script is a sequence of
   launches; every resource manager publishes paths in the pathname space, and
   later commands consume those paths.  ``waitfor`` is the documented
   synchronisation primitive between the two.
2. **Modelled timeline.**  The QNX manuals define exactly when the script
   suspends (``waitfor``/``reopen``), what a foreground process does to the
   rest of the script, and what the default timeouts are.  Given per-driver
   startup latencies from the team's own bench data, those semantics produce a
   useful estimate of time-to-ready -- labelled as an estimate, never as a
   measurement.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from . import qnx
from .model import Command, Entry, Image, ReadyEvent, Timeline
from .policy import Policy


@dataclass
class Step:
    ordinal: int
    command: Command
    resources: List[qnx._Resource] = field(default_factory=list)
    consumes: List[str] = field(default_factory=list)
    wait_path: Optional[str] = None
    wait_seconds: float = 0.0

    @property
    def name(self) -> str:
        return self.command.name

    @property
    def label(self) -> str:
        if self.command.internal:
            return self.command.internal
        return self.name.rsplit("/", 1)[-1] or self.command.raw

    @property
    def kind(self) -> str:
        if self.command.env_assignment:
            return "env"
        if self.command.internal:
            return "internal"
        return "launch"


@dataclass
class Plan:
    image: Image
    policy: Policy
    knowledge: qnx.Knowledge
    steps: List[Step] = field(default_factory=list)
    executables: Dict[str, Entry] = field(default_factory=dict)
    opaque_imports: bool = False
    mounts: List[int] = field(default_factory=list)

    def publisher_for(self, path: str) -> Optional[Step]:
        for step in self.steps:
            for resource in step.resources:
                if resource.matches(path):
                    return step
        return None

    def publishers_of(self, path: str) -> List[Step]:
        out: List[Step] = []
        for step in self.steps:
            for resource in step.resources:
                if resource.matches(path):
                    out.append(step)
                    break
        return out

    def has_unmodelled_resource_manager(self) -> bool:
        for step in self.steps:
            if step.kind != "launch":
                continue
            if self.knowledge.unmodelled_program(step.name) or step.name.rsplit("/", 1)[-1] in self.policy.resources:
                return True
        return False

    def mounted_before(self, ordinal: int) -> bool:
        return any(index < ordinal for index in self.mounts)

    def image_has(self, path: str) -> bool:
        if path in self.executables:
            return True
        for entry in self.image.entries:
            if entry.target == path or entry.target.startswith(path.rstrip("/") + "/"):
                return True
        return False


def _wait_seconds(argv: Sequence[str], default: float = qnx.DEFAULT_WAIT_SECONDS) -> float:
    for token in argv[1:]:
        try:
            return float(token)
        except ValueError:
            continue
    return default


def _path_arguments(argv: Sequence[str]) -> List[str]:
    """Arguments that name a path under ``/dev`` (the documented sync points)."""
    out: List[str] = []
    for token in argv[1:]:
        if token.startswith("/dev/") and "=" not in token:
            out.append(token)
    return out


def build_plan(image: Image, policy: Optional[Policy] = None,
               knowledge: Optional[qnx.Knowledge] = None) -> Plan:
    policy = policy or Policy()
    knowledge = knowledge or qnx.Knowledge(extra=policy.resources)
    plan = Plan(image=image, policy=policy, knowledge=knowledge)

    for entry in image.entries:
        if entry.kind in ("file", "inline") and entry.host:
            plan.executables.setdefault(entry.name, entry)
        if entry.kind == "dir" or entry.raw_target.endswith("/"):
            plan.opaque_imports = True

    ordinal = 0
    for script in image.scripts:
        for command in script.commands:
            step = Step(ordinal=ordinal, command=command)
            ordinal += 1
            if command.internal in ("waitfor", "reopen"):
                path = command.argv[1] if len(command.argv) > 1 else (
                    "/dev/console" if command.internal == "reopen" else None)
                if path:
                    step.wait_path = path
                    step.wait_seconds = _wait_seconds(command.argv)
                    step.consumes = [path]
            elif command.is_launch:
                step.resources = list(knowledge.resources_for(command.name, command.argv))
                step.consumes = _path_arguments(command.argv)
                if command.name.rsplit("/", 1)[-1] == "mount" and len(command.argv) > 1:
                    plan.mounts.append(step.ordinal)
            plan.steps.append(step)

    return plan


def simulate(plan: Plan) -> Timeline:
    """Model the documented script semantics into a timeline."""
    policy = plan.policy
    timeline = Timeline()

    # Everything in the image filesystem already exists when procnto starts the
    # script; the kernel always provides a few paths.
    # (time, path, scope, origin) with scope 'exact' or 'prefix'
    present: List[Tuple[float, str, str, str]] = []
    for path in qnx.KERNEL_PATHS:
        present.append((0.0, path, "exact", "kernel"))
    for entry in plan.image.entries:
        scope = "prefix" if entry.kind == "dir" else "exact"
        present.append((0.0, entry.target, scope, "image"))

    now = 0.0
    unverifiable = plan.has_unmodelled_resource_manager() or plan.opaque_imports

    def earliest(path: str) -> Optional[float]:
        best: Optional[float] = None
        for moment, resource, scope, _origin in present:
            matched = path == resource
            if not matched and scope == "prefix":
                matched = path.startswith(resource.rstrip("/") + "/") or path.startswith(resource)
            if matched and (best is None or moment < best):
                best = moment
        return best

    for step in plan.steps:
        record: Dict[str, object] = {
            "index": step.ordinal,
            "line": step.command.line,
            "source": step.command.source,
            "command": step.command.raw.strip(),
            "kind": step.kind,
            "background": step.command.background,
        }
        if step.command.modifiers.pri is not None:
            record["pri"] = step.command.modifiers.pri

        if step.kind == "env":
            timeline.steps.append(dict(record, start=round(now, 3), end=round(now, 3)))
            continue

        if step.kind == "internal":
            command = step.command
            if command.internal == "display_msg":
                now += policy.display_cost
            elif command.internal == "procmgr_symlink":
                now += policy.spawn_cost / 10.0
            elif command.internal in ("waitfor", "reopen") and step.wait_path:
                available = earliest(step.wait_path)
                if available is None:
                    if policy.assume_unverifiable_ready and unverifiable:
                        # A resource manager BootLens cannot model may well publish
                        # this path: assume it does, after the default latency, and
                        # say so instead of charging the full timeout.
                        available = now + policy.default_latency
                        record["assumed"] = True
                        present.append((available, step.wait_path, "exact", "assumed"))
                    else:
                        now += step.wait_seconds
                        stall = {
                            "index": step.ordinal,
                            "path": step.wait_path,
                            "seconds": round(step.wait_seconds, 3),
                            "reason": "never published",
                            "line": command.line,
                            "source": command.source,
                        }
                        record["stall"] = stall
                        timeline.stalls.append(stall)
                        available = now
                if available > now:
                    waited = available - now
                    now = available
                    stall = {
                        "index": step.ordinal,
                        "path": step.wait_path,
                        "seconds": round(waited, 3),
                        "reason": "assumed ready (unverifiable publisher)" if record.get("assumed")
                        else "waiting for publisher",
                        "line": command.line,
                        "source": command.source,
                    }
                    record["stall"] = stall
                    timeline.stalls.append(stall)
                present.append((now, step.wait_path, "exact", "waitfor"))
            timeline.steps.append(dict(record, start=round(now, 3), end=round(now, 3)))
            continue

        # A launch.
        name = step.name
        long_running = plan.knowledge.long_running_program(name)
        if not step.command.background and long_running:
            timeline.halted = True
            timeline.halted_at = dict(record, start=round(now, 3), end=round(now, 3),
                                      reason="foreground resource manager never returns")
            timeline.steps.append(dict(record, start=round(now, 3), end=round(now, 3),
                                       halted=True))
            timeline.total = now
            return timeline

        start = now
        now += policy.spawn_cost
        for resource in step.resources:
            ready_at = now + policy.latency_for(name)
            present.append((ready_at, resource.path, resource.scope, step.label))
            timeline.ready.append(ReadyEvent(
                index=step.ordinal, path=resource.path, at=ready_at,
                by=step.label, source=step.command.source, line=step.command.line))
        if not step.command.background:
            now += policy.exec_cost
        timeline.steps.append(dict(record, start=round(start, 3), end=round(now, 3),
                                   publishes=[resource.path for resource in step.resources]))

    timeline.total = now
    timeline.ready.sort(key=lambda event: (event.at, event.index))
    return timeline
