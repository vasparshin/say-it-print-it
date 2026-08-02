# text-to-3d-print

Installs the `text-to-3d-print` command (`say-it-print-it` remains as an alias).

**Describe a part out loud. Get a file your printer can actually run.**

## One-minute demo

[`demo/text-to-3d-print-demo.mp4`](demo/text-to-3d-print-demo.mp4) — every
frame is a real capture: a live generation run against Zoo's text-to-cad
API, the assay report on the part it returned, the orientation table for
the winder wheel this project was built around, and the pre-flight gate
refusing a printer that genuinely was mid-print at capture time.

Filming it found two real bugs: `paho-mqtt` and `trimesh` were undeclared
dependencies. Both imports are deferred into exactly the code paths the
offline test suite fakes (telemetry, meshing), so 22 passing tests never
noticed. Fixed in `pyproject.toml`, and recorded here rather than buried,
since being caught by your own thesis is the honest kind of evidence.

Built for the [Zoo API Makeathon](https://zoo.dev/events/api-makeathon), 2026.
Companion to [kcl-assay](https://github.com/vasparshin/kcl-assay), which does
the verification stage.

---

## Why this exists

On 29 July 2026 we took one real part — a bead-chain idler pulley — from a
spoken description to a physical print. It took twelve design review rounds
and four separate failures, and **every one of the four was invisible to the
step that produced it**:

| Stage | What failed | What that stage reported |
|---|---|---|
| CAD generation | The sprocket groove's opening at the rim was a zero-width point. The chain could not enter the feature that existed for it. | Valid closed solid, correct dimensions |
| CAD generation | A 22mm bearing pocket sat behind a 9mm bore. The bearing could only be fitted mid-print. | Pocket correctly sized and placed |
| CAD generation | A 2-degree lead-in chamfer 0.075mm deep — a quarter of an extrusion width. | Chamfer present, angle exactly 2° |
| Slicing | The part was placed upside down, so a pocket floor bridged a 22mm void with supports off. | Sliced successfully, 47 layers |
| Machine control | The job was aimed at the 0.4mm nozzle while sliced for 0.6mm. | Command accepted, `result: SUCCESS` |

Five failures, actually. Not one was caught by a status code, a schema check,
or a render — and a render is what hid the upside-down one.

That is the thesis: **in an AI CAD pipeline, "it worked" is not a claim any
single stage is able to make.** Each stage has to be checked against the
physical reality of the next one.

## What it does

```
speech ──▶ Zoo Agent API ──▶ KCL ──▶ Zoo File Format API ──▶ mesh
                                                              │
                                          kcl-assay verification
                                                              │
                                            slicer (real machine profile)
                                                              │
                                              toolpath review, human sign-off
                                                              │
                                                    pre-flight gate
                                                              │
                                                         printer
```

Zoo's APIs do the two heaviest stages and both are load-bearing — remove
either and there is no pipeline:

- **Agent / Text-to-CAD API** generates and edits the KCL. This is the
  geometry itself, not a garnish.
- **File Format API** converts the result into the mesh the slicer consumes.

Everything after that exists to answer one question: *is this file safe to
send to a machine that heats to 255°C and moves?*

## The checks, and the bug each one comes from

Nothing here is speculative. Every gate was added because something got past
its absence.

- **`assembly.insert`** — sweeps a component's envelope from outside the part
  to its seat. Catches the perfectly-dimensioned, physically unreachable
  pocket.
- **`assembly.opening`** — measures a cavity where it meets the surface, not
  inside it. A groove can be open to a topologist and sealed to a chain.
- **`manufacture.taper_depth`** — compares a taper's diametral change against
  one extrusion width. Separates a 2° draft that prints from a 2° lead-in the
  slicer silently drops.
- **`soundness.mesh_agreement`** — cross-checks the B-rep against a
  tessellation of itself. Found a STEP round trip silently *filling* pockets
  that break the part's outer surface: 28 of 77 on the wheel this project was
  built around, with the face count unchanged and both shapes valid.
  [Written up in full](https://github.com/vasparshin/kcl-assay/blob/main/docs/findings/step-round-trip-loses-pockets.md),
  including a correction to my own first diagnosis, which blamed the importer
  for inflating a 160mm part to 164.6mm. It doesn't — that reading was a
  bounding-box artifact present before anything was written.
- **orientation** — the placed part, not the part in its own coordinate frame.
- **pre-flight** — reads the gcode's requirements, reads live telemetry, and
  **refuses to send** on mismatch. Reads nozzle diameters *from the machine*,
  because the one time that was hardcoded it was hardcoded backwards.

## Install

```bash
pip install -e .
```

## Use

```bash
text-to-3d-print "a bracket for a 608 bearing"
text-to-3d-print "a 2x4 lego brick" --expect 32x16x9.6
text-to-3d-print "..." --json          # for CI; exit code 1 on any failure
```

And the last gate before a heated machine:

```bash
export BAMBU_PRINTER_IP=... BAMBU_PRINTER_ACCESS_CODE=... BAMBU_PRINTER_SERIAL=...
text-to-3d-print preflight sliced.gcode      # exit 1, and nothing sent, on any blocker
```

```
PRE-FLIGHT
  ok     no job in progress: state IDLE
  ok     no active error: print_error 0
  ok     storage present: sdcard True
  ok     printer model: file targets 'Bambu Lab H2D'
  ok     nozzle diameter: file wants 0.6,0.6, printer reports active 0.6
  ok     nozzles read from the printer: T0=left 0.6mm, T1=right 0.4mm
  BLOCK  extruder matches its nozzle: T1 is the right 0.4mm nozzle but the
         file is sliced for [0.6]mm
  ?      build plate: file wants 'Textured PEI Plate'; the printer does not
         report which sheet is fitted, so this needs your eyes

REFUSED — 1 blocker(s). Nothing sent.
```

Three states, not two: `ok`, `BLOCK`, and `?` for what the machine cannot
answer. A check that cannot be determined must not be allowed to look like
one that passed. The build plate is the honest example — `plate_id` is the
plate index inside the 3MF, not which sheet is clipped to the bed — so it
reports unknown and never blocks, because a check that can never pass would
only train you to override it.

As a library:

```python
from say_it_print_it import generate_and_verify

result = generate_and_verify(
    "a bracket for a 608 bearing",
    workdir="/tmp/my-part",
    expected_bbox=(40, 40, 10),
)
print(result.report.to_text())
if result.ok:
    print("printable:", result.part.step_path)
```

## Status

Generation and verification are wired together and working: `zoo ml
text-to-cad export` produces a real STEP (and, where the API supports it,
the editable KCL alongside it) from a natural-language prompt, and every
generated part runs through the exact same assay battery
[kcl-assay](https://github.com/vasparshin/kcl-assay) uses on hand-written
parts — so "the API returned a file" and "the file is something you can
print" are checked as two different claims, not one. 6 tests passing (3
against a faked `zoo` CLI so the suite doesn't need network access, 4 in
kcl-assay's own suite that this project depends on).

**Pre-flight is now in the package too** (`say_it_print_it.preflight`), and
porting it improved it. In the project it came from, the gate could only be
exercised by pointing it at a printer, so its rules were never tested — the
mismatch that actually cancelled a print was an anecdote in a comment. Here
the file-reading, the decision-making and the network are three separate
things: `requirements()` reads gcode, `check()` is pure, and
`fetch_telemetry()` is the only part that needs a machine. Every rule is now
tested against fabricated telemetry, starting with that cancelled print. 22
tests passing.

The remaining gap, stated plainly: slicing, toolpath review, FTPS upload with
integrity verification, and the MQTT start command all exist and are proven
against a real Bambu H2D, but still live as scripts in the forge project this
came from rather than in this package. Pre-flight was ported first on purpose
— it is the stage with a veto.

## Licence

MIT.

## Which way up

Generation and verification answer "is this geometry right". They do not
answer "will this survive the printer", and on 2026-07-30 three parts in one
afternoon proved the gap is real: a bearing wheel, a retaining cap and an
idler all generated correctly, assayed clean, sliced without complaint, and
were about to print upside down. One would have bridged a 22mm bearing pocket
over open air — ruining the exact surface the bearing presses against. All
three were caught by a human looking at a preview, which is not a process.

So orientation is now a measured stage, not a judgement:

```python
from say_it_print_it.orient import advise

advice = advise("part.stl")
print(advice.to_text())
if advice.needs_reorienting:
    ...
```

It reports the downward-facing area steeper than 45° for six candidate
orientations, excluding two things that would otherwise make the number
useless — the part's own base (entirely downward-facing, and resting on the
plate) and shallow self-supporting slopes.

It does **not** judge bridging. A flat roof over a void reads as a 90°
overhang, which is the honest answer: whether a slicer can bridge it depends
on the span and on settings this package cannot see. A large flat-roof number
means *look at this*, not *this fails*.

Validated against parts with known outcomes: it independently recommends
flipping the wheel, the cap and the idler — the three that were wrong — and
leaves the bracket and the knob as generated, which are the two that printed
cleanly.

