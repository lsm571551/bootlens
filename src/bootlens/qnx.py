"""QNX SDP 8.0 knowledge used by BootLens.

Every constant in this file is traceable to the QNX SDP 8.0 documentation
(see ``docs/QNX_REFERENCES.md`` for the exact pages).  Keeping the knowledge
here, rather than sprinkled through the checks, is the point of the tool: a
reviewer can audit what BootLens believes about QNX in one file.

Documented facts encoded below
------------------------------
* A startup script is run by a priority-10 thread in the process manager
  (``mkifs`` -> "script attribute").
* ``waitfor`` and ``reopen`` suspend script interpretation until a ``stat()``
  on the path succeeds; the default wait time is 5.0 s and the wait time
  accepts one decimal place.
* If a program is started in the foreground and does not exit, the rest of the
  script is never executed.
* Script modifiers: ``pri=``, ``cpu=``, ``+session``, ``+critical``,
  ``+external``, ``argv0=``.
* Priorities run 0-255; 0 is the idle thread, 254 the clock IST, 255 the IPI
  IST; unprivileged threads default to 1-63.
* In QNX SDP 8.0 the only kernel/process-manager variant is
  ``procnto-smp-instr``.
"""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence

# --- Documentation constants -------------------------------------------------

SCRIPT_PRIORITY = 10
DEFAULT_WAIT_SECONDS = 5.0
PRIORITY_MIN = 1
PRIORITY_MAX = 255
IDLE_PRIORITY = 0
CLOCK_IST_PRIORITY = 254
IPI_IST_PRIORITY = 255
UNPRIVILEGED_MAX_PRIORITY = 63
QNX8_KERNEL = "procnto-smp-instr"
DEFAULT_PREFIX = "proc/boot"
DEFAULT_MOUNT = "/"

#: Internal commands the process manager understands without a target binary.
INTERNAL_COMMANDS = ("display_msg", "procmgr_symlink", "reopen", "waitfor")

#: Commands that only *appear* internal; ``waitfor`` becomes the /bin/waitfor
#: utility when the script uses the ``+external`` modifier.
EXTERNALISABLE = ("waitfor",)

#: A path whose appearance in the pathname space means "this driver is ready".
#: Resource managers are matched by executable name prefix.


class _Resource:
    __slots__ = ("path", "scope", "note")

    def __init__(self, path: str, scope: str = "prefix", note: str = "") -> None:
        self.path = path
        self.scope = scope
        self.note = note

    def matches(self, path: str) -> bool:
        if self.scope == "exact":
            return path == self.path
        return path == self.path or path.startswith(self.path)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "Resource(%r, %r)" % (self.path, self.scope)


@dataclass
class DaemonProfile:
    """What a long-running QNX program publishes in the pathname space."""

    pattern: str
    resources: Callable[[Sequence[str]], List["_Resource"]]
    description: str = ""
    #: True when the program is a resource manager that never returns.
    long_running: bool = True


def _units(argv: Sequence[str], flag: str) -> List[str]:
    """Collect values of ``-uN`` / ``-u N`` style unit options."""
    out: List[str] = []
    args = list(argv[1:])
    for index, token in enumerate(args):
        if token == flag and index + 1 < len(args):
            out.append(args[index + 1])
        elif token.startswith(flag) and len(token) > len(flag):
            out.append(token[len(flag):])
    return [value.strip(",") for value in out if value and not value.startswith("-")]


def _ser_resources(argv: Sequence[str]) -> List[_Resource]:
    """devc-ser* names its ports /dev/serN, N starting at 1 (QNX docs).

    The unit is set with -uN; without -u the driver numbers the ports it was
    given in order, so the number of positional port specs is the number of
    devices.
    """
    units = _units(argv, "-u")
    numbers: List[str] = []
    for unit in units:
        number = re.match(r"^(\d+)", unit)
        if number:
            numbers.append(number.group(1))
    if not numbers:
        ports = [token for token in argv[1:]
                 if not token.startswith("-") and re.match(r"^[0-9a-fA-Fx]+,[0-9]", token)]
        numbers = [str(index) for index in range(1, max(len(ports), 1) + 1)]
    return [_Resource("/dev/ser%s" % number, "exact",
                      "serial port /dev/ser%s" % number) for number in numbers]


def _con_resources(argv: Sequence[str]) -> List[_Resource]:
    """devc-con creates /dev/con1 .. /dev/con<n>; -n defaults to 4 (max 9)."""
    count = 4
    units = _units(argv, "-n")
    if units:
        try:
            count = int(units[0].split(",")[0])
        except ValueError:
            count = 4
    count = max(1, min(count, 9))
    return [_Resource("/dev/con%d" % number, "exact", "virtual console")
            for number in range(1, count + 1)]


def _pty_resources(argv: Sequence[str]) -> List[_Resource]:
    return [_Resource("/dev/pty", "prefix", "pty directory")]


def _random_resources(argv: Sequence[str]) -> List[_Resource]:
    return [_Resource("/dev/random", "exact"), _Resource("/dev/urandom", "exact")]


def _block_resources(argv: Sequence[str]) -> List[_Resource]:
    """devb-* publishes block devices; only model what the command line names."""
    resources: List[_Resource] = []
    joined = " ".join(argv)
    if "blk=" in joined:
        resources.append(_Resource("/dev/hd0", "prefix", "block device"))
    if "cd=" in joined:
        resources.append(_Resource("/dev/cd0", "prefix", "CD-ROM device"))
    return resources


def _slogger_resources(argv: Sequence[str]) -> List[_Resource]:
    return [_Resource("/dev/slog2", "prefix", "system logger buffers")]


DAEMON_PROFILES: List[DaemonProfile] = [
    DaemonProfile("devc-ser*", _ser_resources, "serial driver (devc-ser*)"),
    DaemonProfile("devc-con*", _con_resources, "console driver (devc-con*)"),
    DaemonProfile("devc-pty*", _pty_resources, "pty manager"),
    DaemonProfile("slogger2", _slogger_resources, "system logger"),
    DaemonProfile("random", _random_resources, "random device"),
    DaemonProfile("devb-*", _block_resources, "block device driver (devb-*)"),
]

#: Long-running programs that must be backgrounded in a startup script.
#: Names come from the QNX SDP 8.0 Utilities Reference.
LONG_RUNNING_PREFIXES = (
    "devc-", "devb-", "devnp-", "devg-", "devu-", "devn-", "smmu-",
    "io-pkt", "io-sock", "fs-", "screen", "pipe", "mqueue", "pci-server",
    "slogger2", "random", "qconn", "sshd", "inetd", "dumper", "slm-",
    "libgles", "app-",
)

#: Programs that are resource managers but whose published paths BootLens
#: cannot know: any ``waitfor`` pointing at them is reported as unverifiable
#: instead of as a defect.
UNMODELLED_DAEMONS = (
    "io-pkt", "io-sock", "fs-", "screen", "pipe", "mqueue", "devg-", "devu-",
    "smmu-", "qconn", "sshd", "inetd", "app-", "libgles",
)

#: Paths the kernel/process manager always provides (documented in the
#: QNX SDP 8.0 Utilities Reference for the process manager).
KERNEL_PATHS = ("/dev/null", "/dev/zero", "/dev/text")

#: Programs that read a path from an argument (so we can infer consumers).
PATH_ARG_PROGRAMS = ("mount", "reopen", "waitfor", "umount", "dd", "cat", "ls")


def profile_for(name: str) -> Optional[DaemonProfile]:
    base = name.rsplit("/", 1)[-1]
    for profile in DAEMON_PROFILES:
        if fnmatch.fnmatchcase(base, profile.pattern):
            return profile
    return None


def is_long_running(name: str) -> bool:
    base = name.rsplit("/", 1)[-1]
    return base.startswith(LONG_RUNNING_PREFIXES)


def is_unmodelled(name: str) -> bool:
    base = name.rsplit("/", 1)[-1]
    return base.startswith(UNMODELLED_DAEMONS)


def published_paths(name: str, argv: Sequence[str]) -> List["_Resource"]:
    profile = profile_for(name)
    if profile is None:
        return []
    return profile.resources(argv)


def describe(name: str) -> str:
    profile = profile_for(name)
    return profile.description if profile else ""


@dataclass
class Knowledge:
    """Policy-extensible view of the tables above."""

    daemon_patterns: List[DaemonProfile] = field(default_factory=lambda: list(DAEMON_PROFILES))
    unmodelled: List[str] = field(default_factory=lambda: list(UNMODELLED_DAEMONS))
    long_running: List[str] = field(default_factory=lambda: list(LONG_RUNNING_PREFIXES))
    extra: Dict[str, List[str]] = field(default_factory=dict)

    def resources_for(self, name: str, argv: Sequence[str]) -> List["_Resource"]:
        base = name.rsplit("/", 1)[-1]
        if base in self.extra:
            return [_Resource(path, "prefix") for path in self.extra[base]]
        for profile in self.daemon_patterns:
            if fnmatch.fnmatchcase(base, profile.pattern):
                return profile.resources(argv)
        return []

    def long_running_program(self, name: str) -> bool:
        base = name.rsplit("/", 1)[-1]
        if base in self.extra:
            return True
        return base.startswith(tuple(self.long_running))

    def unmodelled_program(self, name: str) -> bool:
        base = name.rsplit("/", 1)[-1]
        return base.startswith(tuple(self.unmodelled))
