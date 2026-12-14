# Rule catalogue

Generated from `src/bootlens/checks.py` — run `python scripts/gen_checks_doc.py` after changing a rule.

| Code | Severity | Category | Title |
| --- | --- | --- | --- |
| BL1001 | error | bootstrap | No bootstrap file |
| BL1002 | error | bootstrap | Kernel is not procnto-smp-instr |
| BL1003 | error | bootstrap | Bootstrap has no startup program |
| BL1004 | warning | bootstrap | Bootstrap does not set PATH |
| BL1005 | warning | script | Image has no startup script |
| BL1010 | error | script | Resource manager launched in the foreground |
| BL1011 | warning | script | Command executable is not in the image |
| BL1020 | error | script | Consumer starts before its driver is ready |
| BL1021 | warning | script | waitfor target has no publisher |
| BL1022 | warning | script | reopen target has no publisher |
| BL1023 | warning | script | Console output before reopen |
| BL1024 | warning | priority | Process launched without an explicit priority |
| BL1025 | error | priority | Priority outside the usable range |
| BL1026 | warning | priority | CPU affinity names a core that may not exist |
| BL1027 | warning | script | Consumer reads a path nothing publishes |
| BL1028 | info | priority | Driver starts below the script thread |
| BL1030 | error | image | Duplicate target path in the image |
| BL1031 | error | image | An entry path runs through a symlink |
| BL1032 | warning | image | World-writable executable in the boot image |
| BL1033 | info | image | Binary included raw |
| BL1034 | warning | script | Modelled boot time over budget |
| BL1035 | warning | image | Symlink points inside the image at nothing |
| BL1036 | error | script | Two drivers publish the same path |
| BL1037 | info | image | No RAM ceiling for the image |
| BL1038 | info | image | Image mounted under /proc/boot |

## Bootstrap file

### BL1001 — No bootstrap file

Default severity: **error**

Without a [virtual=...] inline bootstrap file mkifs cannot produce a bootable image.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_bootstrap.html>

### BL1002 — Kernel is not procnto-smp-instr

Default severity: **error**

In QNX SDP 8.0 the only kernel/process-manager variant is procnto-smp-instr; a buildfile naming procnto or procnto-instr cannot load.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_bootstrap.html>

### BL1003 — Bootstrap has no startup program

Default severity: **error**

The first executable in the bootstrap file initialises the board; without a startup-* line the image has no entry point.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_bootstrap.html>

### BL1004 — Bootstrap does not set PATH

Default severity: **warning**

The script inherits _CS_PATH/_CS_LIBPATH from the bootstrap file. Setting PATH and LD_LIBRARY_PATH explicitly keeps command and library lookup independent of defaults.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_bootstrap.html>

## Startup script

### BL1005 — Image has no startup script

Default severity: **warning**

A bootable image normally carries a [+script] file that starts drivers and services.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_script.html>

### BL1010 — Resource manager launched in the foreground

Default severity: **error**

Documented: "If you run a program in the foreground and it doesn't exit, then the rest of the script is never executed, and the system might not become fully operational."

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_script.html>

### BL1011 — Command executable is not in the image

Default severity: **warning**

Documented: for a command to run, its executable must be in the image or on a filesystem started before the command is reached.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_script.html>

### BL1020 — Consumer starts before its driver is ready

Default severity: **error**

Documented: without waitfor the consumer "would run immediately after the driver was started, which could cause it to miss the pathname and fail".

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_sysconf.html>

### BL1021 — waitfor target has no publisher

Default severity: **warning**

waitfor suspends the script until stat() on the path succeeds, for at most its wait time (5.0 s by default). A path nothing publishes costs that timeout on every boot and the next command still fails.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_script.html>

### BL1022 — reopen target has no publisher

Default severity: **warning**

reopen also waits for the device (5.0 s default) and redirects stdio. If the device never appears the script stalls and stdio stays on /dev/text.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_script.html>

### BL1023 — Console output before reopen

Default severity: **warning**

Until reopen is used, all programs write to /dev/text, which the kernel outputs through its debug callout with interrupts disabled. The documentation calls the interrupt latency cost non-trivial.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_script.html>

### BL1027 — Consumer reads a path nothing publishes

Default severity: **warning**

The first open() of that /dev path will fail unless a filesystem mounted later provides it.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_sysconf.html>

### BL1034 — Modelled boot time over budget

Default severity: **warning**

The modelled timeline (documented script semantics plus configured latencies) exceeds the boot budget in the policy file.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_script.html>

### BL1036 — Two drivers publish the same path

Default severity: **error**

Only one resource manager can own a path in the pathname space; the later bind fails and the script carries on as if the device were ready.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_script.html>

## Priorities and CPU affinity

### BL1024 — Process launched without an explicit priority

Default severity: **warning**

Documented: the default priority and policy are specified by procnto and could change in future versions; use the pri= modifier when priority matters.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html>

### BL1025 — Priority outside the usable range

Default severity: **error**

Priorities run 0-255; 0 is the idle thread, 254 the clock IST and 255 the IPI IST. Boot-time processes are privileged, so values above 63 are allowed but must be deliberate.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/overview_Priority_range.html>

### BL1026 — CPU affinity names a core that may not exist

Default severity: **warning**

Documented: at boot, if there is no CPU core with the specified index, the process manager warns and launches the program with no runmask restrictions.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_script.html>

### BL1028 — Driver starts below the script thread

Default severity: **info**

The startup script is interpreted by a priority-10 thread. A driver below that priority is preempted by the script itself until the script finishes, which delays when the device becomes usable.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html>

## Image composition

### BL1030 — Duplicate target path in the image

Default severity: **error**

Two entries for the same target path make the image ambiguous; mkifs fails unless +dupignore is set.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html>

### BL1031 — An entry path runs through a symlink

Default severity: **error**

Documented: symbolic links in the target filesystem are not resolved by mkifs and must not be used in the pathnames of other items in the buildfile.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html>

### BL1032 — World-writable executable in the boot image

Default severity: **warning**

A boot image is the most privileged filesystem in the system; other-write permissions let any process replace code that runs as root.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html>

### BL1033 — Binary included raw

Default severity: **info**

Documented: +raw keeps debug information and stops relocation, which may negatively affect loading and runtime performance.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html>

### BL1035 — Symlink points inside the image at nothing

Default severity: **warning**

mkifs does not check symlink targets; a boot image link into proc/boot that has no file behind it produces a dangling link at boot.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html>

### BL1037 — No RAM ceiling for the image

Default severity: **info**

Setting [ram=...,maxsize] lets mkifs fail the build when the image outgrows the RAM reserved for it, instead of failing on the target.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html>

### BL1038 — Image mounted under /proc/boot

Default severity: **info**

With the default mount and prefix the image lives at /proc/boot, and /proc is searched first for every /proc lookup. The documentation suggests [prefix=""] [mount="/ifs"] for larger systems.

QNX SDP 8.0 reference: <https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html>
