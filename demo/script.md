# text-to-3d-print — 1 minute demo script

Target: ~60 seconds, ~150 words at a measured pace. The premise lands in the
first ten seconds; every claim on screen is a real capture, nothing mocked.

---

## Narration

> On July twenty-ninth we took one part — a bead-chain winder for a roller
> blind — from a spoken description to a thing on the wall. Twelve review
> rounds. And every failure had the same shape: the stage that produced it
> reported success.
>
> The geometry generated cleanly, and was wrong. The slicer placed a part
> upside down and said forty-seven layers. The printer accepted a job aimed
> at the wrong nozzle and said running.
>
> text-to-3d-print is that lesson as a pipeline. Zoo's text-to-CAD API
> generates the part. Every result runs the same assay battery as
> hand-written CAD. Orientation is measured, not judged. And a pre-flight
> gate reads the machine itself — tonight it refused this job because the
> printer was already busy. Real telemetry. Real refusal.
>
> Speech to filament, with a burden of proof at every stage.
>
> "It worked" is not a claim any single stage gets to make.

---

## Screen action

| Time | On screen |
|---|---|
| 0:00-0:08 | The real winder on the wall — the part this project exists because of |
| 0:08-0:22 | Terminal: `text-to-3d-print "a wall bracket for a 608 bearing"` running live against Zoo's text-to-cad API |
| 0:22-0:34 | The assay report on the generated part — findings, not booleans |
| 0:34-0:44 | Orientation table: the winder wheel as-generated vs flipped, flip wins |
| 0:44-0:54 | Pre-flight against the live H2D: BLOCK — a print is already underway. REFUSED, nothing sent |
| 0:54-1:00 | Winder photo, repo URL, #ZooAPIMakeathon |

## Notes

- The pre-flight refusal is not staged: at capture time the machine really
  was mid-print, and the gate really did refuse. That is the whole thesis in
  one line of output.
- Two undeclared dependencies (paho-mqtt, trimesh) were found and fixed
  BECAUSE this demo ran the real paths the offline test suite fakes — noted
  in the README, since finding them is the project's own argument.
