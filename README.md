# say-it-print-it

**Describe a part out loud. Get a file your printer can actually run.**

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
  tessellation of itself. Found a STEP importer inflating a 160mm part to
  164.6mm.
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
say-it-print-it "a bracket for a 608 bearing"
say-it-print-it "a 2x4 lego brick" --expect 32x16x9.6
say-it-print-it "..." --json          # for CI; exit code 1 on any failure
```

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

Slicing, toolpath review, and the pre-flight/printer-send stages all exist
and have been proven individually against real hardware — a Bambu H2D,
sliced headlessly, uploaded over FTPS with integrity verification, started
over MQTT — but as scripts in the forge project this was built from, not
yet wired into this installable package. That is the honest gap: the two
stages Zoo's own APIs do are real and tested here; the stages after them
are proven elsewhere and still need porting in.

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

