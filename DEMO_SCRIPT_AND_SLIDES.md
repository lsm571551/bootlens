# Demo video — script, slides, and shot list

Target length **2:50** (hard limit 3:00). English narration. One terminal, one
browser tab, five slides. No music, no third-party logos.

The whole demo is real output from the repository: every command below is run
against the committed samples, and the numbers quoted are what those commands
print today. If a step misbehaves while recording, the fallback is at the end.

---

## Before you record

```bash
cd bootlens
export PYTHONPATH=src

# warm the cache so nothing loads mid-take
python3 -m bootlens audit samples/field-bug/telemetry.build >/dev/null
python3 -m bootlens audit samples/rpi5-clean/rpi5.build >/dev/null
python3 -m bootlens audit samples/field-bug/telemetry.build -f html -o /tmp/report.html >/dev/null

# a scratch copy so the repository stays pristine during the take
cp -r samples/field-bug /tmp/field-bug
```

* Terminal: 16–18 pt monospace, 100 columns, dark background, 1920×1080.
* Clear the screen before each take; use `clear` between scenes for a visible cut.
* Put the browser on `file:///tmp/report.html` in a second tab, zoomed to 100%.
* Use the repository root as the working directory in every shot.
* Speak to the screen: name the file, then the line, then the consequence.

---

## Timeline and narration

### 0:00–0:18 — The hook (slide 1)

**Screen:** slide 1 only.

**Narration:**
> "This is a QNX boot script. The process manager runs it on a priority-ten
> thread, and if any one of these lines starts a driver in the foreground, the
> script stops there — and so does the system. That bug is one missing ampersand.
> `mkifs` builds the image anyway."

### 0:18–0:38 — What BootLens is (slide 2)

**Screen:** slide 2, then cut to terminal.

**Narration:**
> "BootLens is a static auditor for QNX 8.0 OS images. It parses the mkifs
> buildfile and its startup scripts, works out which driver publishes which
> device, which command reads it, and where the waits are — and reports what
> will happen at boot, before you flash anything."

### 0:38–0:58 — A clean image

**Type:**
```bash
python3 -m bootlens audit samples/rpi5-clean/rpi5.build
```

**On screen (abridged):**
```
   99 [####################]  Boot order, priorities and image composition are consistent
  0 error(s), 0 warning(s), 1 note(s) | modelled script completion 0.15 s
```

**Narration:**
> "A well-formed image scores ninety-nine. Every driver is backgrounded, every
> consumer waits for its device, every process states its priority. The one note
> is a documented performance point about the `/proc/boot` prefix."

### 0:58–1:40 — The field unit

**Type:**
```bash
python3 -m bootlens audit samples/field-bug/telemetry.build
```

**On screen:** the score line, then the findings, scrolled line by line.

**Narration (over the findings):**
> "Now an image ported from 7.x. Twenty-two out of a hundred, and the headline
> is the interesting part: the script stops at `devc-con` and never reaches the
> rest of the image.
>
> Three things are wrong. The kernel line still says `procnto-instr` — QNX 8.0
> only ships `procnto-smp-instr`. `devc-con` is launched in the foreground, so
> the priority-ten script thread blocks on it forever. And `gps-bridge` opens
> `/dev/ser2` with no `waitfor` after its driver started — the exact race the
> QNX manual describes.
>
> The five-second `waitfor` for `/dev/ser3` is the other kind of bug: nothing in
> this image publishes that path, so every boot pays the timeout and then fails
> the next command anyway."

### 1:40–2:10 — Fix, re-audit

**Type:**
```bash
cp -r samples/field-bug /tmp/fix-demo      # (skip if already copied)
cd /tmp/fix-demo
python3 -m bootlens fix telemetry.build
```

**On screen:** the diff with `+ waitfor /dev/ser2` and `+[pri=10] devc-con -n2 &`.

**Narration:**
> "The two mechanical repairs are a diff, not a lecture: insert the wait, add
> the ampersand. Apply it —"

**Type:**
```bash
python3 -m bootlens fix telemetry.build --write
python3 -m bootlens audit telemetry.build --no-color | head -6
```

**On screen:**
```
   71 [##############......]  1 blocking problem(s) with the boot sequence
```
Then:
```bash
sed -i 's/procnto-instr -v/procnto-smp-instr -v/' telemetry.build
python3 -m bootlens audit telemetry.build --no-color | head -6
```

**On screen:**
```
   83 [#################...]  4 warning(s); the sequence works but is fragile
```

**Narration:**
> "Twenty-two to seventy-one automatically, eighty-three once the kernel name is
> corrected. The four warnings left are design decisions: a boot message that
> reaches `/dev/text`, an implicit priority, a sensor that is not in the image,
> and a CPU index beyond the two cores this boot uses. BootLens stops where the
> engineer's judgement starts."

### 2:10–2:32 — Reports and the graph

**Screen:** switch to the browser tab (`file:///tmp/report.html`), scroll once.

**Narration:**
> "The same audit is a self-contained HTML page: the score, each finding with
> its source line and the QNX manual reference, the modelled timeline with the
> five-second stall marked, and this — the publish/consume graph. Solid lines are
> synchronised with `waitfor`; the red dashed line is a command reading a device
> nobody waited for.
>
> JSON and SARIF 2.1.0 go out too, so a QNX image can fail a CI gate with the
> manual link attached."

### 2:32–2:50 — Why this is QNX-specific (slide 4) and close (slide 5)

**Screen:** slides 4, then 5.

**Narration:**
> "Every rule comes from a QNX 8.0 manual sentence — the priority-ten thread, the
> five-second default, the reserved priorities, the one kernel name. The samples
> are QNX 8.0 images for QEMU x86_64 and an aarch64 board. A hundred and
> forty-one tests, no dependencies, MIT. BootLens: know what your image does
> before it boots."

---

## Slides

### Slide 1 — Title
**BootLens**
*A static boot-sequence auditor for QNX SDP 8.0 OS images*
QNX Global Hackathon 2026 · Developer Tooling & Host Tools
`github.com/<owner>/bootlens` · MIT

Visual: a code block of the field-bug script, with the `devc-con` line circled
in red.

### Slide 2 — The gap
Left column: **`mkifs` tells you what it packed.**
Right column: **The process manager decides what happens.**
Below, three bullets:
* script runs on a priority-10 thread
* `waitfor` / `reopen`: 5.0 s, then carries on
* a foreground driver stops the script — and the system

### Slide 3 — What BootLens reports
Five rows, code + consequence:
* `BL1010` foreground resource manager → script never continues
* `BL1020` consumer before driver ready → the documented race
* `BL1021` `waitfor` with no publisher → 5 s per boot, then failure
* `BL1002` `procnto-instr` → not a QNX 8.0 kernel
* `BL1030` duplicate target → image ambiguity
Footer: **25 rules · each linked to its QNX manual page**

### Slide 4 — Where the QNX knowledge lives
Table, 4 rows:
| Code | QNX 8.0 fact |
| `buildfile.py` | mkifs grammar: `[virtual=]`, `[+script]`, prefix/mount, includes |
| `analysis.py` | priority-10 script thread, 5.0 s waits, foreground halt |
| `qnx.py` | `devc-ser*`→`/dev/serN`, `devc-con`→`/dev/con1..n`, `slogger2`→`/dev/slog2` |
| `checks.py` | 25 rules, each with a manual quote |
Footer: `samples/` = QEMU x86_64 + aarch64le images · 141 tests

### Slide 5 — Close
**Know what your image does before it boots.**
```
pip install .
bootlens audit images/board.build
bootlens fix images/board.build --write
```
MIT · Python 3.9+ · no dependencies · SARIF + HTML

---

## Fallback if a live step fails

Every output in this script is reproducible from the repository:

```bash
python3 -m bootlens audit samples/field-bug/telemetry.build -f html -o /tmp/report.html
python3 -m bootlens audit samples/field-bug/telemetry.build -f json > /tmp/field.json
python3 -m bootlens graph samples/field-bug/telemetry.build -f svg > /tmp/graph.svg
```

If the terminal font or scroll misbehaves, cut to the HTML page — it shows the
same findings, lines and graph — and keep the narration identical. If the fixed
copy drifts, re-create it with `cp -r samples/field-bug /tmp/fix-demo` and the
two fix commands.

## Upload checklist

- [ ] Under 3:00 (aim 2:50), 1080p, audible, no music or third-party marks
- [ ] YouTube visibility: **Public** (not unlisted) — the rules require public
- [ ] Title: `BootLens — QNX 8.0 boot-sequence auditor`
- [ ] Description: repository URL, "QNX Global Hackathon 2026 submission",
      command list used in the video
- [ ] Paste the YouTube URL into the Devpost form's video field
- [ ] Repository: public, MIT `LICENSE` visible in the About section
