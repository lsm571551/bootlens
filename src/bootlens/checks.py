"""The rule catalogue and the checks themselves.

Each rule states what QNX SDP 8.0 documents and why the pattern is (or is not)
a problem.  Findings always carry a real ``(file, line)`` so they can be fixed
where they live, and the ones BootLens can repair safely carry a ``fix``
payload that ``bootlens fix`` turns into a patch.
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass
from typing import Dict, List, Optional

from . import qnx
from .analysis import Plan, Step
from .model import Entry, Finding, Image, Timeline
from .policy import Policy

MKIFS_DOC = "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html"
SCRIPT_DOC = "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_script.html"
BOOTSTRAP_DOC = "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_bootstrap.html"
BUILDFILE_DOC = "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/buildfile_structure.html"
PRIORITY_DOC = "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/overview_Priority_range.html"
SYSCONF_DOC = "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_sysconf.html"


@dataclass(frozen=True)
class Rule:
    code: str
    title: str
    severity: str
    category: str  # bootstrap | script | priority | image
    rationale: str
    reference: str


RULES: Dict[str, Rule] = {
    rule.code: rule for rule in [
        Rule("BL1001", "No bootstrap file", "error", "bootstrap",
             "Without a [virtual=...] inline bootstrap file mkifs cannot produce a bootable image.",
             BOOTSTRAP_DOC),
        Rule("BL1002", "Kernel is not procnto-smp-instr", "error", "bootstrap",
             "In QNX SDP 8.0 the only kernel/process-manager variant is procnto-smp-instr; "
             "a buildfile naming procnto or procnto-instr cannot load.",
             BOOTSTRAP_DOC),
        Rule("BL1003", "Bootstrap has no startup program", "error", "bootstrap",
             "The first executable in the bootstrap file initialises the board; without a "
             "startup-* line the image has no entry point.",
             BOOTSTRAP_DOC),
        Rule("BL1004", "Bootstrap does not set PATH", "warning", "bootstrap",
             "The script inherits _CS_PATH/_CS_LIBPATH from the bootstrap file. Setting PATH and "
             "LD_LIBRARY_PATH explicitly keeps command and library lookup independent of defaults.",
             BOOTSTRAP_DOC),
        Rule("BL1005", "Image has no startup script", "warning", "script",
             "A bootable image normally carries a [+script] file that starts drivers and services.",
             SCRIPT_DOC),
        Rule("BL1010", "Resource manager launched in the foreground", "error", "script",
             "Documented: \"If you run a program in the foreground and it doesn't exit, then the "
             "rest of the script is never executed, and the system might not become fully "
             "operational.\"",
             SCRIPT_DOC),
        Rule("BL1011", "Command executable is not in the image", "warning", "script",
             "Documented: for a command to run, its executable must be in the image or on a "
             "filesystem started before the command is reached.",
             SCRIPT_DOC),
        Rule("BL1020", "Consumer starts before its driver is ready", "error", "script",
             "Documented: without waitfor the consumer \"would run immediately after the driver "
             "was started, which could cause it to miss the pathname and fail\".",
             SYSCONF_DOC),
        Rule("BL1021", "waitfor target has no publisher", "warning", "script",
             "waitfor suspends the script until stat() on the path succeeds, for at most its "
             "wait time (5.0 s by default). A path nothing publishes costs that timeout on every "
             "boot and the next command still fails.",
             SCRIPT_DOC),
        Rule("BL1022", "reopen target has no publisher", "warning", "script",
             "reopen also waits for the device (5.0 s default) and redirects stdio. If the device "
             "never appears the script stalls and stdio stays on /dev/text.",
             SCRIPT_DOC),
        Rule("BL1023", "Console output before reopen", "warning", "script",
             "Until reopen is used, all programs write to /dev/text, which the kernel outputs "
             "through its debug callout with interrupts disabled. The documentation calls the "
             "interrupt latency cost non-trivial.",
             SCRIPT_DOC),
        Rule("BL1024", "Process launched without an explicit priority", "warning", "priority",
             "Documented: the default priority and policy are specified by procnto and could "
             "change in future versions; use the pri= modifier when priority matters.",
             MKIFS_DOC),
        Rule("BL1025", "Priority outside the usable range", "error", "priority",
             "Priorities run 0-255; 0 is the idle thread, 254 the clock IST and 255 the IPI IST. "
             "Boot-time processes are privileged, so values above 63 are allowed but must be "
             "deliberate.",
             PRIORITY_DOC),
        Rule("BL1026", "CPU affinity names a core that may not exist", "warning", "priority",
             "Documented: at boot, if there is no CPU core with the specified index, the process "
             "manager warns and launches the program with no runmask restrictions.",
             SCRIPT_DOC),
        Rule("BL1027", "Consumer reads a path nothing publishes", "warning", "script",
             "The first open() of that /dev path will fail unless a filesystem mounted later "
             "provides it.",
             SYSCONF_DOC),
        Rule("BL1028", "Driver starts below the script thread", "info", "priority",
             "The startup script is interpreted by a priority-10 thread. A driver below that "
             "priority is preempted by the script itself until the script finishes, which delays "
             "when the device becomes usable.",
             MKIFS_DOC),
        Rule("BL1030", "Duplicate target path in the image", "error", "image",
             "Two entries for the same target path make the image ambiguous; mkifs fails unless "
             "+dupignore is set.",
             MKIFS_DOC),
        Rule("BL1031", "An entry path runs through a symlink", "error", "image",
             "Documented: symbolic links in the target filesystem are not resolved by mkifs and "
             "must not be used in the pathnames of other items in the buildfile.",
             MKIFS_DOC),
        Rule("BL1032", "World-writable executable in the boot image", "warning", "image",
             "A boot image is the most privileged filesystem in the system; other-write "
             "permissions let any process replace code that runs as root.",
             MKIFS_DOC),
        Rule("BL1033", "Binary included raw", "info", "image",
             "Documented: +raw keeps debug information and stops relocation, which may negatively "
             "affect loading and runtime performance.",
             MKIFS_DOC),
        Rule("BL1034", "Modelled boot time over budget", "warning", "script",
             "The modelled timeline (documented script semantics plus configured latencies) "
             "exceeds the boot budget in the policy file.",
             SCRIPT_DOC),
        Rule("BL1035", "Symlink points inside the image at nothing", "warning", "image",
             "mkifs does not check symlink targets; a boot image link into proc/boot that has no "
             "file behind it produces a dangling link at boot.",
             MKIFS_DOC),
        Rule("BL1036", "Two drivers publish the same path", "error", "script",
             "Only one resource manager can own a path in the pathname space; the later bind "
             "fails and the script carries on as if the device were ready.",
             SCRIPT_DOC),
        Rule("BL1037", "No RAM ceiling for the image", "info", "image",
             "Setting [ram=...,maxsize] lets mkifs fail the build when the image outgrows the RAM "
             "reserved for it, instead of failing on the target.",
             MKIFS_DOC),
        Rule("BL1038", "Image mounted under /proc/boot", "info", "image",
             "With the default mount and prefix the image lives at /proc/boot, and /proc is "
             "searched first for every /proc lookup. The documentation suggests [prefix=\"\"] "
             "[mount=\"/ifs\"] for larger systems.",
             MKIFS_DOC),
    ]
}


@dataclass
class Context:
    image: Image
    plan: Plan
    timeline: Timeline
    policy: Policy

    def make(self, code: str, message: str, source: str, line: int,
             detail: str = "", hint: str = "", severity: Optional[str] = None,
             data: Optional[dict] = None, column: int = 1) -> Finding:
        rule = RULES[code]
        level = severity or rule.severity
        return Finding(rule=code, severity=level, message=message, source=source,
                       line=line, detail=detail, hint=hint, column=column,
                       data=data or {})


# --- helpers -----------------------------------------------------------------

def _basename(name: str) -> str:
    return name.rsplit("/", 1)[-1]


def _between_waitfor(plan: Plan, path: str, after: int, before: int) -> bool:
    for step in plan.steps:
        if after < step.ordinal < before and step.wait_path:
            if step.wait_path == path or step.wait_path.startswith(path.rstrip("/") + "/") \
                    or path.startswith(step.wait_path.rstrip("/") + "/"):
                return True
    return False


def _image_provides(image: Image, path: str) -> bool:
    for entry in image.entries:
        if entry.kind == "link" and entry.target == path:
            return True
        if entry.target == path or entry.target.startswith(path.rstrip("/") + "/"):
            return True
    return False


# --- bootstrap ---------------------------------------------------------------

def check_bootstrap(ctx: Context) -> List[Finding]:
    out: List[Finding] = []
    image = ctx.image
    if not image.bootfiles:
        out.append(ctx.make("BL1001", "No bootstrap file: this buildfile cannot make a bootable image",
                            image.path, 1,
                            detail="Expected an inline [virtual=<cpu>,elf] bootstrap file holding "
                                   "the startup program and procnto.",
                            hint="Add e.g. [virtual=aarch64le,elf] .boot = { startup-... / PATH=... / procnto-smp-instr }"))
        return out

    for boot in image.bootfiles:
        entry = boot.entry
        kernel = boot.kernel
        if kernel is None:
            out.append(ctx.make("BL1002", "Bootstrap file has no kernel line",
                                entry.source, entry.line,
                                detail="QNX SDP 8.0 loads procnto-smp-instr after the startup program.",
                                hint="Add 'procnto-smp-instr -v' as the last line of the bootstrap file."))
        else:
            name = _basename(kernel[0])
            if name != qnx.QNX8_KERNEL:
                out.append(ctx.make(
                    "BL1002", "Bootstrap names %r, but QNX SDP 8.0 only ships %s"
                    % (name, qnx.QNX8_KERNEL), entry.source, entry.line,
                    detail="The 8.0 Building Embedded Systems guide states that the only variant "
                           "of the kernel and process manager has the full name procnto-smp-instr.",
                    hint="Use procnto-smp-instr."))

        if boot.startup is None:
            out.append(ctx.make("BL1003", "Bootstrap file has no startup-* program",
                                entry.source, entry.line,
                                detail="The first executable in the bootstrap file initialises "
                                       "the board and loads the next program.",
                                hint="Put the BSP's startup-<board> line first."))
        elif not _basename(boot.startup[0]).startswith("startup"):
            out.append(ctx.make(
                "BL1003", "First bootstrap command is %r, not a startup-* program"
                % _basename(boot.startup[0]), entry.source, entry.line,
                hint="The first line should launch the board's startup program."))

        has_path = "PATH" in boot.env
        has_ld = "LD_LIBRARY_PATH" in boot.env
        if not has_path:
            out.append(ctx.make(
                "BL1004", "Bootstrap file does not set PATH", entry.source, entry.line,
                detail="Commands in the script resolve through _CS_PATH from the bootstrap file; "
                       "an explicit PATH makes that visible and portable."
                       + ("" if has_ld else " LD_LIBRARY_PATH is missing too."),
                hint="Add PATH=/proc/boot:/sbin:/bin:/usr/bin:/usr/sbin:/usr/libexec and "
                     "LD_LIBRARY_PATH=/proc/boot:/lib:/usr/lib:/lib/dll."))
        elif not has_ld:
            out.append(ctx.make(
                "BL1004", "Bootstrap file does not set LD_LIBRARY_PATH", entry.source, entry.line,
                severity="info",
                hint="Add LD_LIBRARY_PATH=/proc/boot:/lib:/usr/lib:/lib/dll if programs load "
                     "shared objects from the image."))
    return out


# --- script structure --------------------------------------------------------

def check_script_presence(ctx: Context) -> List[Finding]:
    if ctx.image.scripts:
        return []
    return [ctx.make("BL1005", "Image has no [+script] startup script", ctx.image.path, 1,
                     detail="Nothing starts drivers or services after procnto initialises.",
                     hint="Add [+script] .script = { ... } with the driver launches.")]


def check_foreground_daemons(ctx: Context) -> List[Finding]:
    out: List[Finding] = []
    for step in ctx.plan.steps:
        if step.kind != "launch" or step.command.background:
            continue
        if not ctx.plan.knowledge.long_running_program(step.name):
            continue
        note = qnx.describe(step.name)
        out.append(ctx.make(
            "BL1010", "%s runs in the foreground and never returns" % _basename(step.name),
            step.command.source, step.command.line,
            detail=("This is a %s." % note if note else
                    "BootLens classifies this program as a long-running resource manager.")
                   + " The script blocks here, so nothing after this line runs.",
            hint="Append ' &' so the resource manager runs in the background.",
            data={"fix": {"action": "background", "source": step.command.source,
                          "line": step.command.line}}))
    return out


def check_executables(ctx: Context) -> List[Finding]:
    out: List[Finding] = []
    for step in ctx.plan.steps:
        if step.kind != "launch":
            continue
        name = step.name
        base = _basename(name)
        if name.startswith("/"):
            if _image_provides(ctx.image, name):
                continue
            candidates = [base]
        else:
            candidates = [base]
        if any(candidate in ctx.plan.executables for candidate in candidates):
            continue
        if ctx.plan.mounted_before(step.ordinal):
            out.append(ctx.make(
                "BL1011", "%s is not in the IFS; it is expected from a mounted filesystem" % base,
                step.command.source, step.command.line, severity="info",
                detail="A filesystem is mounted earlier in the script, so this can resolve at "
                       "run time. BootLens cannot verify the contents of that filesystem."))
            continue
        if ctx.plan.opaque_imports:
            out.append(ctx.make(
                "BL1011", "Cannot verify that %s is in the image" % base,
                step.command.source, step.command.line, severity="info",
                detail="The buildfile imports a directory wholesale, so its contents are not "
                       "visible to BootLens."))
            continue
        out.append(ctx.make(
            "BL1011", "%s is not in the image and no filesystem is mounted before it" % base,
            step.command.source, step.command.line,
            detail="For a command to run, its executable must be in the image or on a filesystem "
                   "started before the command is reached.",
            hint="Add %s to the image or start its filesystem first." % base))
    return out


def check_missing_waitfor(ctx: Context) -> List[Finding]:
    out: List[Finding] = []
    plan = ctx.plan
    for step in plan.steps:
        if step.kind != "launch":
            continue
        for path in step.consumes:
            publisher = plan.publisher_for(path)
            if publisher is None or publisher.ordinal == step.ordinal:
                continue
            if publisher.ordinal > step.ordinal:
                out.append(ctx.make(
                    "BL1020", "%s reads %s before line %d starts the driver that publishes it"
                    % (_basename(step.name), path, publisher.command.line),
                    step.command.source, step.command.line,
                    detail="At this point %s does not exist yet, so the open() fails."
                           % path,
                    hint="Move this command after the driver launch (and its waitfor)."))
                continue
            if not publisher.command.background:
                continue  # BL1010 already explains that the script stops at the driver
            if _between_waitfor(plan, path, publisher.ordinal, step.ordinal):
                continue
            out.append(ctx.make(
                "BL1020", "%s uses %s with no waitfor after %s started"
                % (_basename(step.name), path, _basename(publisher.name)),
                step.command.source, step.command.line,
                detail="%s was started in the background at line %d. Nothing synchronises the two, "
                       "so this command can run before the driver has registered %s -- the race "
                       "the QNX documentation warns about."
                       % (_basename(publisher.name), publisher.command.line, path),
                hint="Insert 'waitfor %s' immediately before this line." % path,
                data={"fix": {"action": "insert_waitfor", "path": path,
                              "source": step.command.source, "line": step.command.line}}))
    return out


def check_wait_targets(ctx: Context) -> List[Finding]:
    out: List[Finding] = []
    plan = ctx.plan
    unmodelled = plan.has_unmodelled_resource_manager() or plan.opaque_imports
    for step in plan.steps:
        if step.kind != "internal" or not step.wait_path:
            continue
        internal = step.command.internal
        path = step.wait_path
        code = "BL1021" if internal == "waitfor" else "BL1022"
        timeout = step.wait_seconds

        if _image_provides(ctx.image, path):
            out.append(ctx.make(
                code, "%s %s is already satisfied by the image filesystem" % (internal, path),
                step.command.source, step.command.line, severity="info",
                detail="The path exists as soon as the image is mounted, so this call returns "
                       "immediately; it documents the dependency but does not order anything."))
            continue

        publisher = plan.publisher_for(path)
        if publisher is None:
            severity = "warning"
            if unmodelled:
                severity = "info"
            elif ctx.policy.strict_waitfor:
                severity = "error"
            detail = ("%s suspends the script for at most %.1f s (the default is 5.0 s) waiting for a "
                      "path that nothing in this image publishes." % (internal, timeout))
            if unmodelled:
                detail += (" The image also starts resource managers BootLens cannot model, so the "
                           "wait may be satisfied by one of them.")
            out.append(ctx.make(
                code, "%s %s: nothing in this image publishes that path" % (internal, path),
                step.command.source, step.command.line, severity=severity, detail=detail,
                hint="Start the driver that publishes it, or drop the wait.",
                data={"stall_seconds": timeout}))
            continue

        if publisher.ordinal > step.ordinal:
            out.append(ctx.make(
                code, "%s %s: the publisher starts later (line %d)"
                % (internal, path, publisher.command.line),
                step.command.source, step.command.line,
                detail="The path cannot appear before line %d, so this call always burns its "
                       "%.1f s timeout." % (publisher.command.line, timeout),
                hint="Move the wait after the driver launch.",
                data={"stall_seconds": timeout}))
            continue

        if not publisher.command.background:
            out.append(ctx.make(
                code, "%s %s: the publisher is a foreground command" % (internal, path),
                step.command.source, step.command.line, severity="info",
                detail="The script already blocks on that command, so the wait is unreachable "
                       "unless the command is backgrounded."))
    return out


def check_unpublished_consumers(ctx: Context) -> List[Finding]:
    out: List[Finding] = []
    unmodelled = ctx.plan.has_unmodelled_resource_manager() or ctx.plan.opaque_imports
    for step in ctx.plan.steps:
        if step.kind != "launch":
            continue
        for path in step.consumes:
            if ctx.plan.publisher_for(path) is not None:
                continue
            if _image_provides(ctx.image, path):
                continue
            severity = "info" if unmodelled else "warning"
            out.append(ctx.make(
                "BL1027", "%s uses %s, which no driver in this image publishes"
                % (_basename(step.name), path),
                step.command.source, step.command.line, severity=severity,
                detail="Unless a later mount provides it, opening %s fails." % path))
    return out


def check_console(ctx: Context) -> List[Finding]:
    steps = [step for step in ctx.plan.steps if step.kind == "internal"]
    first_reopen = next((step for step in steps if step.command.internal == "reopen"), None)
    early = [step for step in steps if step.command.internal == "display_msg"
             and (first_reopen is None or step.ordinal < first_reopen.ordinal)]
    if not early:
        return []
    line = early[0].command.line
    count = len(early)
    message = ("1 display_msg call runs before reopen" if count == 1
               else "%d display_msg calls run before reopen" % count)
    return [ctx.make(
        "BL1023", message,
        early[0].command.source, line,
        detail="Until reopen redirects stdio, programs write to /dev/text. The kernel emits that "
               "through its debug callout with interrupts disabled, which the documentation "
               "flags as a non-trivial interrupt-latency cost.",
        hint="Start the console driver earlier and reopen /dev/serN or /dev/con1 before the "
             "first message, or keep boot messages short.")]


# --- priorities --------------------------------------------------------------

def check_priorities(ctx: Context) -> List[Finding]:
    out: List[Finding] = []
    for step in ctx.plan.steps:
        if step.kind != "launch":
            continue
        pri = step.command.modifiers.pri
        name = _basename(step.name)
        if pri is None:
            if ctx.policy.require_explicit_priority:
                out.append(ctx.make(
                    "BL1024", "%s has no [pri=] modifier" % name,
                    step.command.source, step.command.line,
                    detail="The default priority and policy are set by procnto and may change "
                           "between versions, so the boot order this image depends on is implicit.",
                    hint="Add an explicit [pri=N] (or [pri=Nf] for FIFO)."))
            continue
        if pri == qnx.IDLE_PRIORITY:
            out.append(ctx.make("BL1025", "%s uses priority 0, the idle priority" % name,
                                step.command.source, step.command.line,
                                hint="Use 1-63 for unprivileged work; the script itself runs at 10."))
        elif pri > qnx.PRIORITY_MAX:
            out.append(ctx.make("BL1025", "%s uses priority %d; the maximum is 255" % (name, pri),
                                step.command.source, step.command.line))
        elif pri >= qnx.CLOCK_IST_PRIORITY:
            out.append(ctx.make(
                "BL1025", "%s uses priority %d, reserved for kernel ISTs" % (name, pri),
                step.command.source, step.command.line,
                detail="254 is the per-processor clock IST and 255 the IPI IST."))
        elif pri > qnx.UNPRIVILEGED_MAX_PRIORITY:
            out.append(ctx.make(
                "BL1025", "%s uses priority %d, above the unprivileged ceiling of 63" % (name, pri),
                step.command.source, step.command.line, severity="info",
                detail="Priorities of 64 and above need PROCMGR_AID_PRIORITY. Boot-time processes "
                       "run privileged, so this works, but it is a deliberate choice worth stating."))
        elif pri < qnx.SCRIPT_PRIORITY and step.command.background:
            out.append(ctx.make(
                "BL1028", "%s starts at priority %d, below the script thread's 10" % (name, pri),
                step.command.source, step.command.line,
                detail="The priority-10 script thread preempts it for as long as the script runs.",
                hint="Raise it above 10 if the device must be ready while the script continues."))
    return out


def check_cpu_affinity(ctx: Context) -> List[Finding]:
    out: List[Finding] = []
    cores = ctx.policy.max_cpus
    for boot in ctx.image.bootfiles:
        if boot.startup:
            for index, token in enumerate(boot.startup):
                if token == "-P" and index + 1 < len(boot.startup):
                    try:
                        cores = int(boot.startup[index + 1])
                    except ValueError:
                        pass
                elif token.startswith("-P") and len(token) > 2:
                    try:
                        cores = int(re.sub(r"[^0-9]", "", token))
                    except ValueError:
                        pass
    if cores <= 0:
        return out
    for step in ctx.plan.steps:
        cpu = step.command.modifiers.cpu
        index = None
        if isinstance(cpu, int):
            index = cpu
        if index is None:
            continue
        if index >= cores:
            out.append(ctx.make(
                "BL1026", "%s is bound to cpu %d but the image uses at most %d core(s)"
                % (_basename(step.name), index, cores),
                step.command.source, step.command.line,
                detail="The process manager warns at boot and launches it without a runmask.",
                hint="Use 0-%d or remove the [cpu=] modifier." % (cores - 1)))
    return out


# --- image composition -------------------------------------------------------

def check_image_composition(ctx: Context) -> List[Finding]:
    out: List[Finding] = []
    image = ctx.image
    dupignore = bool(image.attrs.get("dupignore"))

    seen: Dict[str, Entry] = {}
    for entry in image.entries:
        if entry.kind == "dir":
            continue
        first = seen.get(entry.target)
        if first is None:
            seen[entry.target] = entry
            continue
        severity = "info" if dupignore else "error"
        out.append(ctx.make(
            "BL1030", "%s is defined twice (first at line %d)" % (entry.target, first.line),
            entry.source, entry.line, severity=severity,
            detail=("+dupignore is set, so mkifs keeps the first definition and ignores this one."
                    if dupignore else
                    "mkifs refuses duplicate target paths unless +dupignore is set, so the build "
                    "fails or the wrong file lands in the image."),
            hint="Remove one entry or set [+dupignore] deliberately."))

    links = {entry.target: entry for entry in image.entries if entry.kind == "link"}
    for link_path, link in links.items():
        for entry in image.entries:
            if entry is link:
                continue
            if entry.target.startswith(link_path.rstrip("/") + "/"):
                out.append(ctx.make(
                    "BL1031", "%s is placed under the symlink %s" % (entry.target, link_path),
                    entry.source, entry.line,
                    detail="mkifs does not resolve symlinks when placing files, so the file is "
                           "unreachable through that path at boot.",
                    hint="Place the file at its real path instead."))

    for entry in image.entries:
        if entry.kind != "link" or not entry.link_target:
            continue
        target = entry.link_target
        if not target.startswith("/"):
            target = posixpath.normpath(posixpath.join(posixpath.dirname(entry.target), target))
        prefix = "/" + image.prefix.strip("/")
        if target.startswith(prefix + "/") or target == prefix:
            if not _image_provides(image, target):
                out.append(ctx.make(
                    "BL1035", "%s points at %s, which is not in the image" % (entry.target, target),
                    entry.source, entry.line,
                    detail="mkifs does not verify symlink targets; this link is dangling at boot."))

    for entry in image.entries:
        perms = entry.attrs.get("perms")
        if not perms or entry.kind not in ("file", "inline", "fifo"):
            continue
        text = str(perms)
        world_write = False
        numeric = re.fullmatch(r"0?([0-7]{3,4})", text)
        if numeric:
            mode = int(numeric.group(1), 8)
            world_write = bool(mode & 0o002)
        else:
            for clause in text.split(","):
                clause = clause.strip()
                if clause.startswith(("o+", "a+", "o=", "a=")) and "w" in clause[2:]:
                    world_write = True
        if world_write:
            out.append(ctx.make(
                "BL1032", "%s is world-writable in the boot image" % entry.target,
                entry.source, entry.line,
                detail="perms=%s lets any process rewrite a file that boot code runs as root."
                       % text,
                hint="Use perms=755 for executables, 644 for data."))

    for entry in image.entries:
        if entry.booleans.get("raw") and entry.kind in ("file", "inline"):
            out.append(ctx.make(
                "BL1033", "%s is included with +raw" % entry.target,
                entry.source, entry.line, severity="info",
                detail="Debug information is kept and the file is not relocated, so the image is "
                       "larger and loads differently.",
                hint="Use +raw only for files you debug on the target."))

    if "ram" not in image.attrs:
        bootable = bool(image.bootfiles) or "virtual" in image.attrs
        if bootable:
            out.append(ctx.make(
                "BL1037", "Buildfile sets no RAM ceiling ([ram=...,maxsize])", image.path, 1,
                detail="Without a maxsize, mkifs cannot fail the build when the image outgrows "
                       "the RAM reserved for it; the target discovers it instead.",
                hint="Add [ram=0x...,maxsize] for the board."))

    prefix = "/" + image.prefix.strip("/")
    if image.prefix.strip("/") == qnx.DEFAULT_PREFIX and image.mount == "/":
        out.append(ctx.make(
            "BL1038", "Image is mounted under /proc/boot",
            image.path, 1,
            detail="The documentation notes that /proc is always mounted first and always "
                   "searched first, so every lookup under this prefix pays for it on larger "
                   "systems.",
            hint="Consider [prefix=\"\"] [mount=\"/ifs\"] and PATH=/ifs.",
            severity="info"))
    return out


def check_publishers(ctx: Context) -> List[Finding]:
    out: List[Finding] = []
    seen: Dict[str, Step] = {}
    for step in ctx.plan.steps:
        if step.kind != "launch":
            continue
        for resource in step.resources:
            if resource.scope != "exact":
                continue
            first = seen.get(resource.path)
            if first is None:
                seen[resource.path] = step
                continue
            out.append(ctx.make(
                "BL1036", "%s and %s both publish %s"
                % (_basename(first.name), _basename(step.name), resource.path),
                step.command.source, step.command.line,
                detail="Started at lines %d and %d; the second resource manager cannot own that "
                       "path, and the script does not notice."
                       % (first.command.line, step.command.line),
                hint="Give the driver a different unit number."))
    return out


def check_budget(ctx: Context) -> List[Finding]:
    budget = ctx.policy.budget_seconds
    if budget is None:
        return []
    timeline = ctx.timeline
    if timeline.halted:
        return []  # BL1010 already covers a script that never finishes
    if timeline.total <= budget:
        return []
    return [ctx.make(
        "BL1034", "Modelled script completion is %.2f s, budget is %.2f s"
        % (timeline.total, budget),
        ctx.image.path, 1,
        detail="The model applies the documented waitfor/reopen semantics with the latencies in "
               "the policy file. It is an estimate to steer the design, not a measurement.",
        hint="Shorten waits, move work out of the boot script, or start slow drivers earlier.")]


CHECKS = (
    check_bootstrap,
    check_script_presence,
    check_foreground_daemons,
    check_executables,
    check_missing_waitfor,
    check_wait_targets,
    check_unpublished_consumers,
    check_console,
    check_priorities,
    check_cpu_affinity,
    check_image_composition,
    check_publishers,
    check_budget,
)


def run_checks(ctx: Context) -> List[Finding]:
    findings: List[Finding] = []
    for check in CHECKS:
        findings.extend(check(ctx))
    filtered: List[Finding] = []
    for finding in findings:
        if ctx.policy.ignores(finding.rule, finding.source, finding.message):
            continue
        finding.severity = ctx.policy.severity_for(finding.rule, finding.severity)
        filtered.append(finding)
    order = {"error": 0, "warning": 1, "info": 2}
    filtered.sort(key=lambda item: (order.get(item.severity, 3), item.source,
                                    item.line, item.rule))
    return filtered
