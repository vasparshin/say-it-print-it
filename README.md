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

## Status

Early. The stages all exist and have been proven individually against real
hardware — a Bambu H2D, sliced headlessly, uploaded over FTPS with integrity
verification, started over MQTT. This repository is where they become one
installable thing that works against *your* printer and *your* Zoo key rather
than ours.

## Licence

MIT.
