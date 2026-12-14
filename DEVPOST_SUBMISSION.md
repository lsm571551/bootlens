# BootLens — Devpost submission text

**Category:** Developer Tooling & Host Tools
**Repository:** `https://github.com/<owner>/bootlens` (public, MIT)
**Video:** `https://youtu.be/<id>` (under 3 minutes)
**Tagline:** A static boot-sequence auditor for QNX 8.0 OS images.

---

## Inspiration

A QNX system boots by executing a script that `mkifs` baked into the image. The
process manager runs that script on a **priority-10 thread**, suspends it at
`waitfor` and `reopen` until a path appears (5.0 seconds, then it gives up), and
stops for good if a foreground program decides not to exit. The manuals say so
plainly — and then the same manuals describe, in a calm aside, exactly how
teams get it wrong:

> "If you run a program in the foreground and it doesn't exit, then the rest of
> the script is never executed, and the system might not become fully
> operational." — *mkifs, Script files*

> "Without the waitfor command, the peelmaster program would run immediately
> after the driver was started, which could cause it to miss the /dev/spud
> pathname and fail." — *System configuration*

I kept meeting these bugs in ported 7.x images: one missing `&`, one missing
`waitfor`, a kernel line still saying `procnto-instr` although QNX SDP 8.0 ships
only `procnto-smp-instr`. Nothing in the toolchain catches them. `mkifs` happily
builds the image; the board tells you at 5 a.m. on a cold boot, over a serial
cable, one line at a time.

The buildfile is a program, and it was the only program in the system nobody
was analysing. That is the tool I wanted.

## What it does

BootLens reads a QNX SDP 8.0 OS image buildfile the way the process manager
will, and reports what happens at boot.

It parses the real `mkifs` grammar — sticky and per-file attributes, inline
files with their braces intact, `[+include]` fragments, environment variables,
`[virtual=…]` bootstrap files, external and inline `[+script]` files, and the
script modifier language (`pri=20f`, `cpu=2`, `+session`, `+external`,
`argv0=`). From that it builds a **publish/consume plan**: which resource
manager publishes which `/dev` path, in what order the script launches them,
which command reads a path, and where a `waitfor` sits between the two.

Then 25 rules, each tied to a documented QNX behaviour:

* **BL1010** — a resource manager launched in the foreground will stop the
  script there, forever.
* **BL1020** — a consumer reads `/dev/ser2` with no `waitfor` after the driver
  started: the documented race.
* **BL1021/BL1022** — a `waitfor`/`reopen` whose path nothing publishes: a
  5-second tax on every boot, followed by a failing command.
* **BL1023** — `display_msg` before `reopen` writes to `/dev/text`, which the
  kernel emits with interrupts disabled.
* **BL1002** — the kernel line is not `procnto-smp-instr`, the only variant in
  8.0.
* **BL1024/BL1025/BL1026** — implicit priorities, priorities outside the
  0–255 range or in the IST-reserved top end, `cpu=` beyond the boot CPU count.
* **BL1030–BL1038** — duplicate target paths, files placed under a symlink
  (`mkifs` does not resolve those), world-writable boot binaries, dangling
  links, `+raw`, missing RAM ceilings, `/proc/boot` lookup cost.

Because ordering and timeouts are documented, BootLens also **models the boot**:
a worst-case stall budget and an estimated time-to-ready built from documented
semantics plus per-driver latencies the team supplies. It is labelled as a
model — it never claims a measurement.

`bootlens fix` repairs the two mechanical mistakes (`waitfor` insertion,
backgrounding a resource manager) as a unified diff. Everything else is a design
decision and is left to the engineer, with a hint.

Output goes where teams already look: a terminal report, JSON, SARIF 2.1.0 for
GitHub code scanning (rule metadata carries the QNX manual URL), and a single
self-contained HTML page with the publish/consume graph.

## How we built it

Python 3, standard library only — no dependencies, no install step required.
The pipeline is deliberately small and inspectable:

* `buildfile.py` — hand-written tokenizer/parser for the documented `mkifs`
  grammar, keeping `(file, line)` for every object so findings point at real
  source lines (including inside external scripts).
* `qnx.py` — the QNX knowledge in one auditable place: internal commands,
  timeouts, priority constants, and the daemon→path table from the Utilities
  Reference (`devc-ser*` → `/dev/serN`, `devc-con` → `/dev/con1..n` with `-n`
  defaulting to 4, `slogger2` → `/dev/slog2/...`).
* `analysis.py` — the plan and the timeline simulator (sequential script
  interpretation, background publish latencies, unresolved waits charged at
  their timeout, foreground resource managers halting the run).
* `checks.py` — 25 rules, each with a rationale string and manual reference;
  `bootlens rules BL1020` prints both.
* `report/` — text, JSON, SARIF 2.1.0, HTML; `graph.py` renders DOT or a
  dependency-free SVG; `fix.py` applies the mechanical repairs.
* `policy.py` — thresholds, suppressions, latencies, and custom resource
  managers, so the tool fits a team instead of the other way round.

Samples are four QNX SDP 8.0 images: a clean aarch64le board image, an x86_64
QEMU image with `io-pkt`, a split buildfile with `[+include]` and an external
`startup.sh`, and a "field unit" carrying five defects ported over from 7.x.

## Challenges

**Getting the grammar right without `mkifs` in the loop.** The buildfile
language is line-oriented and full of context: an attribute on its own line is
sticky, one on a file line is not; inline file content must not be parsed at all
(not even `#` comments); `[include]`, `virtual` and `module` describe the line
they are on rather than every file after it. Writing the parser from the
documentation, then pinning each corner with a test, was most of the work.

**Telling "defect" from "I don't know".** A `waitfor /dev/socket` after
`io-pkt` is not a bug — BootLens just cannot see `io-pkt`'s paths. Reporting it
as an error would make the tool untrustworthy in a week. So unmodelled resource
managers and directory imports downgrade to *unverifiable*, and the timeline
assumes the path appears instead of charging a fake five-second timeout.

**A model that does not lie.** Early versions printed a total time as if it were
measured. Now every latency is a named policy value with a documented default,
the report says "modelled", and a policy switch models the pessimistic case
instead.

## Accomplishments

* A parser that survives the awkward parts of real buildfiles — sticky
  attributes, inline braces, includes, external scripts — with line-accurate
  findings.
* 25 rules that each quote the documented behaviour they enforce, so a finding
  can be argued with instead of just obeyed.
* A fix mode that turns a failure into a reviewable diff: on the sample image,
  **22 (F) → 71 (C) automatically, → 83 (B)** with the kernel rename, with the
  remaining warnings being genuine design choices.
* 141 unit tests, no dependencies, CI-ready exit codes, SARIF and HTML output.
* A boot budget an engineer can actually argue about: "this image can stall
  5.04 s before it stops entirely, and here are the three lines responsible."

## What we learned

* The QNX buildfile is a program with a scheduler, and the manual is unusually
  honest about its failure modes — those sentences are a rule catalogue waiting
  to be written. Most of BootLens's value came from reading the documentation
  closely rather than from clever analysis.
* Priorities are cheap to specify and expensive to leave implicit: the manual
  warns that procnto's defaults may change between versions, which means an
  image that boots correctly today has an unstated dependency on a default.
* A tool's credibility is inversely proportional to its false positives. The
  `unverifiable` class cost more design effort than any rule and is the reason
  the output can be trusted.

## What's next

* **Target-side verification.** A tiny QNX companion that records real
  per-driver readiness (`/dev` appearance times from `slog2`) and writes the
  latencies back into the policy file, turning the model into a calibrated
  prediction.
* **More of the image.** Extend the graph to libraries (`autoso` resolution)
  and to `/dev` trees created at runtime, so image size and boot budget are one
  report.
* **A VS Code surface.** The findings already carry locations and SARIF; an
  editor extension that underlines the script line and offers the `waitfor`
  insertion as a quick fix is a small step from here.
* **A rule set for the ports.** `qnx-ports`-style projects would benefit from
  checks on the `qnx/` build files and porting layers; `[+include]` and
  variable handling are already in place.

## Built with

Python 3 (standard library only) · `mkifs` buildfile grammar · QNX SDP 8.0
documentation · SARIF 2.1.0 · hand-rolled SVG · `unittest`

## Try it out

```bash
git clone https://github.com/<owner>/bootlens && cd bootlens
PYTHONPATH=src python3 -m bootlens audit samples/field-bug/telemetry.build
PYTHONPATH=src python3 -m bootlens fix samples/field-bug/telemetry.build
PYTHONPATH=src python3 -m bootlens audit samples/rpi5-clean/rpi5.build -f html -o report.html
PYTHONPATH=src python3 -m unittest discover -s tests -t .
```

For a guided tour, [`docs/TUTORIAL.md`](docs/TUTORIAL.md) is a 20-minute codelab
(five steps to read the script, two repairs, one CI gate). We are entering it
for the **Best Codelab / Tutorial** bonus prize.

## Evidence of QNX use

BootLens is a host-based developer tool, the second class of project the rules
allow: it "builds, tests, analyzes, or otherwise supports software targeting
QNX 8.0". The QNX connection is in the code, not the README:

* **QNX-specific grammar and files.** `src/bootlens/buildfile.py` implements the
  `mkifs` buildfile grammar — `[virtual=aarch64le,elf]` bootstrap files,
  `[+script]` script files, `prefix`/`mount` path resolution, `[+include]`,
  attribute stickiness — against QNX SDP 8.0 images.
* **QNX-specific semantics.** `analysis.py` models the priority-10 script
  thread, the 5.0 s `waitfor`/`reopen` default, and the foreground-halts-script
  behaviour. `qnx.py` encodes the documented priority ranges (0/254/255
  reserved, unprivileged ≤ 63) and the required `procnto-smp-instr` name.
* **QNX-specific output.** Findings name QNX paths and utilities (`/dev/serN`,
  `/dev/slog2`, `/proc/boot`, `devc-con`), and each rule links to its QNX
  manual page; SARIF carries those links into GitHub code scanning.
* **QNX images in the repository.** `samples/rpi5-clean` (aarch64le,
  `startup-rpi5`), `samples/qemu-x86_64` (`startup-x86_64`, QEMU target),
  `samples/external-script`, `samples/field-bug` — all written as SDP 8.0
  buildfiles and audited by the test suite.
* **Build and run instructions** name QNX SDP 8.0 (qnx800), the QEMU x86_64 and
  aarch64le targets, and note that `mkifs` from that SDP builds the images while
  BootLens needs only Python. Auditing does not require a QNX licence; building
  the images does.
