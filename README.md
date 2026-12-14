# BootLens

**A static boot-sequence auditor for QNX SDP 8.0 OS images.**
You give it the `mkifs` buildfile. It tells you, before you flash anything,
which driver the script will block on, which command will race its device, which
`waitfor` will burn five seconds of every boot, and which process is running at
a priority nobody chose.

Built for the **QNX Global Hackathon 2026 — Developer Tooling & Host Tools**
category.

```
$ bootlens audit samples/field-bug/telemetry.build

BootLens  QNX 8.0 boot audit
  image      samples/field-bug/telemetry.build
  target     x86_64,elf   kernel procnto-instr   prefix /proc/boot
  script     7 command(s) in 1 file(s)

   22 [####................]  The startup script stops at '[pri=10] devc-con -n2'
                              and never reaches the rest of the image
  3 error(s), 4 warning(s), 1 note(s) | script stops at 5.04 s (never completes)
```

---

## The problem

A QNX image boots by running a script written into the image. The script is
parsed by `mkifs` and executed by a **priority-10 thread in the process
manager**; `waitfor` and `reopen` suspend it until a path appears, for at most
5.0 seconds by default. The QNX manuals are explicit about how this goes wrong:

> "If you run a program in the foreground and it doesn't exit, then the rest of
> the script is never executed, and the system might not become fully
> operational." — *mkifs, Script files*

> "Without the waitfor command, the peelmaster program would run immediately
> after the driver was started, which could cause it to miss the /dev/spud
> pathname and fail." — *System configuration*

These are not exotic bugs. They are one missing `&`, one missing `waitfor`, and
they survive review because **the artefact that contains them is not code**:
`mkifs` reports what it packed, not what will happen at 5 a.m. on a cold boot.
The people who hit them are the people flashing a board, watching a serial port,
and guessing.

BootLens reads that artefact the way the process manager will, and states the
consequences in the vocabulary the documentation already uses.

## What it does

1. **Parses** the buildfile the way `mkifs` does: sticky and per-file
   attributes, inline files (braces kept verbatim), `[+include]` fragments,
   environment variables, `[virtual=…]` bootstrap files, external and inline
   `[+script]` files, and the script modifier grammar (`pri=`, `cpu=`,
   `+session`, `+external`, `argv0=`).
2. **Builds the publish/consume plan**: which resource manager publishes which
   path, in what order the script launches things, which commands read `/dev`
   paths, and where `waitfor`/`reopen` sit between them.
3. **Applies 25 rules** grounded in the QNX SDP 8.0 manuals — bootfile
   structure, foreground resource managers, missing `waitfor`, orphan waits,
   `/dev/text` console output, priority range and explicitness, CPU affinity,
   duplicate targets, symlinks used as directories, permissions, RAM ceilings.
4. **Models the boot**: the documented semantics (sequential interpretation,
   timeouts, priority-10 script thread) plus per-driver latencies from your own
   bench data produce a time-to-ready estimate and, more usefully, a
   **worst-case stall budget**.
5. **Repairs what is mechanical**: `bootlens fix` inserts the missing
   `waitfor` and appends the missing `&`, as a diff you can review.
6. **Reports where the team already looks**: terminal, JSON, SARIF for GitHub
   code scanning, and one self-contained HTML page with the dependency graph.

## Quick start

No installation, no dependencies, Python 3.9+:

```bash
git clone <this repository> bootlens && cd bootlens

# the buggy image
PYTHONPATH=src python3 -m bootlens audit samples/field-bug/telemetry.build

# the clean one
PYTHONPATH=src python3 -m bootlens audit samples/rpi5-clean/rpi5.build

# every image in a tree, one line each
PYTHONPATH=src python3 -m bootlens scan samples
```

Or install the `bootlens` command (pip with setuptools, as on any normal Python
install):

```bash
pip install .
bootlens audit my-image.build -f html -o bootlens.html
```

A launcher script in the repository does the same without installing:
`bin/bootlens audit samples/field-bug/telemetry.build`.

## What you get

```
$ bootlens audit samples/field-bug/telemetry.build

  [ERROR BL1010] devc-con runs in the foreground and never returns
      samples/field-bug/telemetry.build:28   Resource manager launched in the foreground
      This is a console driver (devc-con*). The script blocks here, so nothing after
      this line runs.
      hint: Append ' &' so the resource manager runs in the background.

  [ERROR BL1020] gps-bridge uses /dev/ser2 with no waitfor after devc-ser8250 started
      samples/field-bug/telemetry.build:24   Consumer starts before its driver is ready
      devc-ser8250 was started in the background at line 23. Nothing synchronises the
      two, so this command can run before the driver has registered /dev/ser2 -- the
      race the QNX documentation warns about.
      hint: Insert 'waitfor /dev/ser2' immediately before this line.

  [WARNING BL1021] waitfor /dev/ser3: nothing in this image publishes that path
      ...
```

Every finding carries a rule code, the exact `file:line`, the sentence from the
manual that makes it a defect, and a hint. `bootlens rules BL1020` prints the
long form with the reference URL.

### Editing, not just advising

```
$ bootlens fix samples/field-bug/telemetry.build
--- a/samples/field-bug/telemetry.build
+++ b/samples/field-bug/telemetry.build
@@ -21,11 +21,12 @@
     slogger2 &

     [pri=11] devc-ser8250 -u1 0x3f8,4 -u2 0x2f8,3 &
+    waitfor /dev/ser2
     [pri=15] gps-bridge -d /dev/ser2 &

     waitfor /dev/ser3 5
     [pri=12 cpu=3] counters-service &
-    [pri=10] devc-con -n2
+    [pri=10] devc-con -n2 &
 }
```

On the sample image this takes the audit from **22 (F)** to **71 (C)**; renaming
the kernel to the QNX 8.0 name takes it to **83 (B)**. The four warning-level
findings that remain are design decisions — a boot message that reaches
`/dev/text`, an implicit priority, a `waitfor` for a sensor that is not in the
image, and a CPU index beyond the configured core count.

## Reports

| Command | Output |
| --- | --- |
| `bootlens audit IMAGE` | terminal report with score, findings, modelled readiness |
| `bootlens audit IMAGE -f json` | everything: entries, script, timeline, findings |
| `bootlens audit IMAGE -f sarif` | SARIF 2.1.0 with rule metadata and `helpUri` links to the QNX manual |
| `bootlens audit IMAGE -f html -o r.html` | standalone page: score, findings with source snippets, timeline table, publish/consume graph |
| `bootlens graph IMAGE -f dot` | Graphviz for a design review |
| `bootlens graph IMAGE -f svg` | dependency-free SVG of the boot sequence |
| `bootlens fix IMAGE [--write]` | unified diff, or the patch applied in place |
| `bootlens rules [CODE]` | the rule catalogue and its documentation |
| `bootlens scan DIR` | every `*.build` under a tree, one line each |

Exit codes are CI-friendly: `0` clean, `1` findings at or above `--fail-on`
(default `warning`), `2` the buildfile or policy could not be read.

```yaml
- name: QNX image boot audit
  run: |
    PYTHONPATH=src python3 -m bootlens audit images/board.build \
      --fail-on error -f sarif -o bootlens.sarif
```

## Policy: your thresholds, your latencies

Drop `bootlens.toml` next to the buildfile (see
[`bootlens.example.toml`](bootlens.example.toml)):

```toml
[general]
fail_on = "error"
max_cpus = 4
require_explicit_priority = true

[timeline]
budget_seconds = 3.0

[latency]
"devc-ser*" = 0.35
"devb-*"    = 0.60

[[resources]]
command = "telemetry-service"
publishes = ["/dev/telemetry"]
```

The `[[resources]]` block is how BootLens learns your own resource managers:
once a service's paths are known, the same `waitfor` and race checks apply to it
as to `devc-ser8250`.

## Why this is QNX 8.0-specific

The hackathon asks for a meaningful connection to QNX 8.0, not a README that
mentions it. This is the mapping.

| BootLens | QNX SDP 8.0 fact it implements | Source |
| --- | --- | --- |
| `buildfile.py` | the `mkifs` grammar: sticky/per-file attributes, inline files, `[+include]`, `prefix`/`mount` path resolution, `virtual` bootstrap | mkifs |
| `buildfile.py: parse_modifiers` | `pri=N[f\|r\|o]`, `cpu=N`, `+session`, `+critical`, `+external`, `argv0=` | mkifs, Script files |
| `analysis.py` | script executed sequentially by a priority-10 thread; `waitfor`/`reopen` suspend it for 5.0 s by default | mkifs; The script file |
| `qnx.py: DAEMON_PROFILES` | `devc-ser*` → `/dev/serN`, `devc-con` → `/dev/con1..n` (`-n` default 4), `slogger2` → `/dev/slog2/...` | Utilities Reference |
| `checks.py: BL1002` | "the only variant of the kernel and process manager has the full name procnto-smp-instr" | The bootstrap file |
| `checks.py: BL1010` | a foreground program that does not exit stops the script | mkifs |
| `checks.py: BL1020` | the documented `waitfor` race | System configuration |
| `checks.py: BL1021/1022` | `waitfor`/`reopen` timeouts and their default | The script file |
| `checks.py: BL1023` | `/dev/text` writes disable interrupts in the kernel callout | The script file |
| `checks.py: BL1025` | priorities 0–255; 0 idle, 254 clock IST, 255 IPI IST; unprivileged ≤ 63 | Programmer's Guide |
| `checks.py: BL1031` | mkifs does not resolve symlinks when placing files | mkifs |
| `checks.py: BL1038` | `/proc` is searched first for `/proc/boot` paths | mkifs |

`docs/QNX_REFERENCES.md` collects the exact quotes and URLs behind each line.

## How it works

```
buildfile ──► buildfile.py ──► model.Image ──► analysis.build_plan ──► Plan
   │             (grammar)        │                     │
   │                              │                     ├─► analysis.simulate ──► Timeline
   │                              │                     └─► checks.run_checks ──► Findings
   │                              │                                              │
   └── policy.toml ───────────────┴──────────────► assessment.Assessment ◄───────┘
                                                          │
                        report/{text,json,sarif,html} ◄───┴───► graph (DOT/SVG) / fix
```

| Module | Responsibility |
| --- | --- |
| `buildfile.py` | tokenizer and parser for the documented `mkifs` grammar; line-accurate |
| `qnx.py` | the QNX knowledge: internal commands, timeouts, priorities, daemon→path table |
| `analysis.py` | publish/consume plan and the modelled timeline |
| `checks.py` | 25 rules, each with rationale and manual reference |
| `assessment.py` | the score, grade and one-sentence verdict |
| `graph.py` | publish/consume graph as DOT or dependency-free SVG |
| `fix.py` | the two mechanical repairs, applied as a reviewable diff |
| `report/` | text, JSON, SARIF 2.1.0, standalone HTML |
| `policy.py` | thresholds, latencies, suppressions, custom resource managers |

**The model is a model.** It uses the documented behaviour of the script
interpreter (ordering, timeouts, what blocks) plus latency numbers you supply.
It says "modelled completion 0.27 s", never "measured". Calibrate `[latency]`
from your board and the estimate becomes useful for comparing designs; treat it
as truth and it will not be.

## Requirements

* **BootLens itself**: Python 3.9+ on Linux, macOS or Windows. No third-party
  packages. No QNX licence needed to run an audit.
* **The images it audits**: OS images built for **QNX SDP 8.0 (qnx800)** with
  `mkifs` from that SDP. The samples target **QEMU x86_64**
  (`samples/qemu-x86_64`, `startup-x86_64`) and an **aarch64le board**
  (`samples/rpi5-clean`, `startup-rpi5`). Building those images needs the SDP
  and its `mkifs`; auditing them needs neither.
* BootLens never invokes `mkifs`, and never needs `${QNX_TARGET}`: the buildfile
  and its scripts are the whole input.

## Samples

| Sample | What it demonstrates | Audit |
| --- | --- | --- |
| `samples/rpi5-clean` | a well-formed 8.0 image: backgrounded drivers, every dependency waited for, explicit priorities | 99 · A · 0 errors, 1 note |
| `samples/qemu-x86_64` | QEMU image with `io-pkt`: shows how an unmodelled resource manager is reported | 98 · A · 0 errors, 2 notes |
| `samples/field-bug` | five real defects: 7.x kernel name, foreground `devc-con`, missing `waitfor`, orphan `waitfor`, `cpu=3` on a 2-core boot | 22 · F · 3 errors, 4 warnings |
| `samples/external-script` | `[+include]` fragment plus an external `startup.sh` — patches land in the script file | 86 · B · 1 error, 2 notes |

## Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -t . -v

# or the whole end-to-end check: tests, every report format, and a fix round-trip
sh scripts/validate.sh
```

141 tests, standard library only: the parser's grammar corners (sticky
attributes, inline braces, includes, variable expansion, external scripts, line
numbers), every rule with both a positive and a false-positive case, the
timeline, the graph, all four report formats, the policy loader, and the CLI
including `fix --write` followed by a re-audit.

## Limitations

* Static analysis. BootLens cannot know what a `devb-*` driver will find on the
  bus, or how long your flash actually takes.
* Resource prediction covers the documented default device names in
  `qnx.py`. Drivers BootLens does not model are reported as *unverifiable*, not
  as defects, and a directory import (`[type=dir]`) makes executables
  unverifiable in the same way.
* The script subset is the documented one: no loops, pipes, redirection or
  subshells, because mkifs script files have none either.
* The score is a communication device. The findings, the lines, and the manual
  references are the product.

## Documentation

* [`docs/TUTORIAL.md`](docs/TUTORIAL.md) — a 20-minute codelab: read a boot
  script like the process manager, then fix one.
* [`docs/CHECKS.md`](docs/CHECKS.md) — every rule with its rationale.
* [`docs/QNX_REFERENCES.md`](docs/QNX_REFERENCES.md) — the QNX SDP 8.0 quotes
  and URLs behind the rules.
* [`docs/sample-report.html`](docs/sample-report.html) — a generated report, so
  you can see the output without running anything.

## Licence

MIT — see [LICENSE](LICENSE).
