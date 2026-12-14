# Codelab: read a QNX 8.0 boot script like the process manager

**What you will do:** take a QNX SDP 8.0 OS image buildfile, find the four
things that break a boot, repair two of them with a tool, and prove the repair
with a re-audit. About 20 minutes, no QNX licence and no board required.

**What you need:** Python 3.9+ and this repository.

```bash
git clone <repository> bootlens && cd bootlens
export PYTHONPATH=src
```

**What you will learn**

1. what `mkifs` puts in an image, and what the process manager does with it;
2. why a resource manager without `&` stops the boot;
3. why a consumer without `waitfor` is a race;
4. what an orphan `waitfor` really costs;
5. how to read BootLens's score, findings and graph;
6. how to fix the mechanical problems and keep the design ones.

---

## Step 1 — Look at the script the way QNX runs it

Open the sample image:

```bash
sed -n '18,30p' samples/field-bug/telemetry.build
```

You should see a `[+script]` block. QNX documents three facts that matter here:

* the process manager interprets this file **on a priority-10 thread**;
* `waitfor` and `reopen` **suspend** that thread until `stat()` on the path
  succeeds, for at most **5.0 seconds** by default;
* if a foreground program does not exit, **the rest of the script never runs**.

So the file is not a list of "things that start". It is one thread walking a
list, blocking at every line that can block.

**Checkpoint:** which lines in this block can suspend or end the walk?

<details><summary>Answer</summary>

`waitfor /dev/ser3 5` suspends for up to five seconds, and
`[pri=10] devc-con -n2` ends the walk: `devc-con` is a resource manager, it
never exits, and it has no `&`.
</details>

---

## Step 2 — Ask the auditor

```bash
python3 -m bootlens audit samples/field-bug/telemetry.build
```

The first screen gives you the verdict and the reason:

```
   22 [####................]  The startup script stops at '[pri=10] devc-con -n2'
                              and never reaches the rest of the image
  3 error(s), 4 warning(s), 1 note(s) | script stops at 5.04 s (never completes)
```

Twenty-two out of a hundred, and the headline is not "style". The image does not
finish booting.

**Checkpoint:** why does BootLens say "5.04 s" rather than "0 s"? Because the run
reaches the halt only after paying the orphan `waitfor`'s five seconds first.

---

## Step 3 — Read the three errors

Scroll the findings. Each one names a rule, a `file:line`, a consequence, and the
manual sentence behind it.

1. **BL1002** — the bootfile says `procnto-instr`. QNX SDP 8.0's Building
   Embedded Systems guide states that in this release the only kernel and
   process manager variant is `procnto-smp-instr`.
2. **BL1010** — `devc-con` runs in the foreground. The script stops at line 28.
3. **BL1020** — `gps-bridge` opens `/dev/ser2`, and its driver was started in the
   background at line 23 with no `waitfor` in between.

For the long version of any rule, with the reference URL:

```bash
python3 -m bootlens rules BL1020
```

---

## Step 4 — Understand the warnings before you silence them

```
BL1023  display_msg runs before reopen        -> stdio is on /dev/text
BL1024  slogger2 has no [pri=]                -> the default may change
BL1021  waitfor /dev/ser3 has no publisher    -> 5 s per boot, then failure
BL1026  counters-service is bound to cpu 3    -> the image uses at most 2 cores
```

None of these stops the boot. All of them make it fragile, slower, or dependent
on something nobody chose. This is the line BootLens draws: **errors stop the
boot, warnings make it fragile, notes are context** — and it never silently
"fixes" a design decision.

---

## Step 5 — Let the tool do the mechanical part

Work on a copy:

```bash
cp -r samples/field-bug /tmp/lab && cd /tmp/lab
PYTHONPATH=$OLDPWD/../../src python3 -m bootlens fix telemetry.build
```

(If `$OLDPWD` bothers you, run `export PYTHONPATH=<repo>/src` first.)

You get a diff, not an edit:

```diff
     [pri=11] devc-ser8250 -u1 0x3f8,4 -u2 0x2f8,3 &
+    waitfor /dev/ser2
     [pri=15] gps-bridge -d /dev/ser2 &
...
-    [pri=10] devc-con -n2
+    [pri=10] devc-con -n2 &
```

Apply it and re-audit:

```bash
python3 -m bootlens fix telemetry.build --write
python3 -m bootlens audit telemetry.build --no-color | head -6
```

**22 → 71.** The two defects with exactly one correct repair are gone; the rest
still need a human.

---

## Step 6 — Make the decision the tool cannot make

The kernel name is a fact, not a judgement:

```bash
sed -i 's/procnto-instr -v/procnto-smp-instr -v/' telemetry.build
python3 -m bootlens audit telemetry.build --no-color | head -6
```

**83 (B).** Four warnings remain. Pick one and decide:

* move `reopen` earlier, or accept that the first message goes to `/dev/text`
  with the kernel writing it with interrupts disabled;
* add `[pri=13]` to `slogger2`, or state that procnto's default is acceptable;
* remove `waitfor /dev/ser3`, or start the driver that publishes it;
* change `cpu=3` to a core that exists, or remove it.

Re-run after each change. The score is a summary; the findings are the work.

---

## Step 7 — See the shape of the boot

```bash
python3 -m bootlens graph samples/field-bug/telemetry.build -f svg > /tmp/boot.svg
python3 -m bootlens audit samples/field-bug/telemetry.build -f html -o /tmp/report.html
```

Open the HTML: score, findings with source snippets, the modelled timeline, and
the publish/consume graph. **Solid arrows are synchronised by `waitfor`;
dashed red arrows are commands reading a device nobody waited for.** That red
arrow is `gps-bridge` — the bug you fixed in step 5.

---

## Step 8 — Put it in CI

```bash
python3 -m bootlens audit samples/field-bug/telemetry.build --fail-on error -f sarif -o out.sarif
echo "exit=$?"   # 1: the image has blocking findings
```

Upload `out.sarif` with `github/codeql-action/upload-sarif`, and each finding
appears in the repository's code-scanning tab with the QNX manual page attached.
See `.github/workflows/ci.yml` in this repository for a working job.

---

## Where to go next

* run `python3 -m bootlens scan <a tree of buildfiles>` over a BSP or product
  tree (add `-f json` for a dashboard);
* write a `bootlens.toml` with your board's `max_cpus`, a boot budget, and
  per-driver latencies measured on the target — the modelled timeline becomes a
  design instrument;
* teach it your own resource managers with a `[[resources]]` block and the same
  `waitfor`/race rules apply to your service.

**The one rule that outlives the tool:** a boot script is a program on a
priority-10 thread. Read it like one.
