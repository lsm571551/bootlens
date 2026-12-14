# QNX SDP 8.0 facts BootLens is built on

Every rule in BootLens exists because the QNX SDP 8.0 documentation states
something specific about how an OS image starts. This file collects those
statements with the page they come from, so a reviewer can check the tool's
assumptions instead of trusting them.

All pages below are the QNX SDP 8.0 documentation (page footer
"Page updated: November 05, 2026"), read while building this project.

## 1. The startup script and how the process manager runs it

**mkifs, "Script files:"**

<https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html#mkifs__ScriptFiles>

> "By specifying the [+script] attribute, you're telling mkifs that the
> specified file is a script file, a sequence of commands to be executed when
> the process manager has completed its startup. The script is run by a
> priority 10 thread."

> "If you run a program in the foreground and it doesn't exit, then the rest of
> the script is never executed, and the system might not become fully
> operational."

Used by: `BL1010` (foreground resource manager), `BL1028` (driver priority
below 10), the modelled timeline (script thread priority and sequential
interpretation).

## 2. waitfor, reopen and their timeouts

**The script file — QNX SDP 8.0 Building Embedded Systems**

<https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_script.html>

> "waitfor pathname [wait_time] — Wait until a stat() on the given pathname
> succeeds. The wait_time value can include one decimal digit to specify tenths
> of a second. The default is 5.0 seconds."

> "reopen [ device_path [ wait_time ] ] — Redirect standard input, standard
> output, and standard error to the specified device. Also suspend the
> interpretation of the script file for the specified amount of time to allow
> the device to appear [...] The default is 5.0 seconds."

> "Until the reopen command is used to select a specific device, all programs
> have their standard input, output, and error directed to /dev/text by
> default."
>
> "Writing to /dev/text causes the kernel to output the data to its debug
> kernel callout (typically a serial port). Because the kernel disables
> interrupts during the data transfer and serial ports are slow, the length of
> time during which interrupts are disabled on the CPU that's writing the
> message could be non-trivial and impact interrupt latency."

Used by: `BL1021`, `BL1022`, `BL1023`, and the stall accounting in the
timeline (an unresolved wait costs exactly its timeout).

## 3. Why a missing waitfor is a race, not a style issue

**System configuration — QNX SDP 8.0 Building Embedded Systems**

<https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_sysconf.html>

> "Without the waitfor command, the peelmaster program would run immediately
> after the driver was started, which could cause it to miss the /dev/spud
> pathname and fail."

Used by: `BL1020` — the exact failure this rule reports, with the same fix the
manual shows (`driver & / waitfor /dev/spud / peelmaster`).

## 4. Script modifiers

**mkifs, "Script files:"** (same page as §1)

Modifiers: `argv0=value`, `cpu=number`, `+critical`, `+external`,
`pri=priority [sched_policy]`, `+session`. The scheduling letters are `f`
(FIFO), `r` (round-robin) and `o` (other, currently round-robin).

> "The default priority and policy are specified by procnto, and could change
> in future versions of the QNX OS. If the priority and scheduling policy of
> the processes are important to you, be sure to use the pri= modifier."

**The script file, "Binding processes to a CPU core"**

> "At boot time, if there is no CPU core with the specified index, the process
> manager displays a warning message and launches the program with no runmask
> restrictions."

Used by: `BL1024` (no explicit priority), `BL1025` (range), `BL1026` (cpu
index), `BL1028`, and the parser's modifier handling.

## 5. Priority ranges

**Programmer's Guide, "Priority range"**

<https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/overview_Priority_range.html>

> "Threads can have a scheduling priority ranging from 0 to 255 (the highest
> priority), independent of the scheduling policy, but three priorities are
> reserved for system threads: 0 — per-processor idle thread, 254 —
> per-processor clock IST, 255 — per-processor IPI IST."
>
> "Unprivileged threads can have a priority ranging from 1 to 63 (by default);
> threads with the PROCMGR_AID_PRIORITY ability enabled are allowed to set
> priorities above 63."

Used by: `BL1025`.

## 6. QNX SDP 8.0 has exactly one kernel name

**The bootstrap file — Building Embedded Systems**

<https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_bootstrap.html>

> "In this release, the only variant of the kernel and process manager has the
> full name procnto-smp-instr, so you must use this name in the buildfile."

Used by: `BL1002` — images ported from 7.x that still say `procnto-instr` do
not boot on 8.0, and nothing else in the toolchain says so.

## 7. Buildfile attributes BootLens reasons about

**mkifs** (<https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html>)

* `prefix` — "Default is proc/boot when building a bootable image" and is added
  to the path named by `mount` (default `/`). The same page notes the cost:
  "the system's /proc filesystem is always mounted first and is always searched
  first for any file that starts with /proc", suggesting `[prefix=""]`
  `[mount="/ifs"]` for larger systems. → `BL1038`, target path resolution.
* `type=link` — "Symbolic links in the target filesystem are not resolved by
  mkifs and must not be used in the pathnames of other items in the buildfile.
  For instance, this won't work: `[type=link] mylink=mydir` /
  `mylink/targetfile=hostfile`". → `BL1031`.
* `+raw` — "the file is treated as a data file [...] Specifying +raw for
  binaries may negatively affect their loading and runtime performance." →
  `BL1033`.
* `dupignore` — duplicate target paths make mkifs fail unless `+dupignore` is
  set. → `BL1030`.
* `ram=[start][-end][,maxsize]` — "If the output image requires more RAM than
  this value, an error is reported." → `BL1037`.
* `perms` / `dperms` — numeric or symbolic modes, `*` means the host file's
  permissions; inline files get 0666 on non-Windows hosts when the mode is
  `*`. → `BL1032`.

## 8. Device names BootLens predicts

| Utility | Paths | Source |
| --- | --- | --- |
| `devc-ser*` | `/dev/serN`, N starting at 1, set with `-u` | <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/d/devc-ser8250.html> — "Each device is given a name in the pathname space of /dev/ser n, where n starts at 1 (unless changed via the -u option)" |
| `devc-con`, `devc-con-hid` | `/dev/con1` … `/dev/con<n>`, `-n` default 4, max 9 | <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/d/devc-con.html> — "creates and manages the devices /dev/con1, /dev/con2, and so on, up to the number of ports specified by the -n option" |
| `slogger2` | `/dev/slog2/...` buffer nodes | <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/s/slogger2.html> — `/dev/slog2/critical`, `/dev/slog2/error`, … |
| `random` | `/dev/random`, `/dev/urandom` | Utilities Reference |
| `devb-*` | `/dev/hd0*`, `/dev/cd0*` when the command line asks for `blk=` / `cd=` | Utilities Reference |

Everything else — `io-pkt*`, `fs-*`, `screen`, `pipe`, custom services — is
treated as **unverifiable**: a `waitfor` on such a path is reported as a note,
never as a defect.

## 9. Bootfile environment

**The bootstrap file** (same page as §6): the lines after the startup program
"define environment variables that provide the paths of the standard utilities
and the standard libraries to the program to which the startup code will
transfer control", setting `_CS_PATH` and `_CS_LIBPATH`.

Used by: `BL1004` — a script command resolves through those settings, so
BootLens reports when they are left implicit.
