"""Command line entry point.

    text-to-3d-print "a 2x4 lego brick"
    text-to-3d-print "a bracket for a 608 bearing" --expect 40x40x10
    text-to-3d-print "..." --json          # for CI; exit code 1 on any failure
    text-to-3d-print preflight sliced.gcode
    text-to-3d-print orient part.stl

`preflight` is the last gate before a heated machine: it reads what the
sliced file requires, reads live telemetry from the printer, and exits 1
without sending anything if they disagree.

Exit code is 1 if the generated part fails assay, so this drops straight
into CI without a wrapper -- same convention as kcl-assay's own CLI.
"""

from __future__ import annotations

import argparse
import sys
import tempfile

from .pipeline import generate_and_verify
from .preflight import preflight as run_preflight


def _parse_size(text: str) -> tuple[float, float, float]:
    parts = text.lower().replace("*", "x").split("x")
    if len(parts) != 3:
        raise argparse.ArgumentTypeError(
            f"expected three dimensions like 160x160x14, got {text!r}"
        )
    return tuple(float(p) for p in parts)  # type: ignore[return-value]


def _preflight_main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        prog="text-to-3d-print preflight",
        description="Refuse to start a print whose requirements do not match the machine.",
    )
    ap.add_argument("gcode", help="the sliced file that would be sent")
    ap.add_argument("--json", action="store_true", help="emit machine-readable checks")
    args = ap.parse_args(argv)

    try:
        pf = run_preflight(args.gcode)
    except FileNotFoundError:
        print(f"text-to-3d-print preflight: no such file: {args.gcode}", file=sys.stderr)
        return 2
    except RuntimeError as exc:
        print(f"text-to-3d-print preflight: {exc}", file=sys.stderr)
        return 2

    print(pf.to_json() if args.json else pf.to_text())
    return 1 if pf.refused else 0


def _orient_main(argv: list[str]) -> int:
    import argparse

    ap = argparse.ArgumentParser(
        prog="text-to-3d-print orient",
        description="Measure which way up a part should print.")
    ap.add_argument("mesh", help="STL (or STEP) file to assess")
    args = ap.parse_args(argv)
    from pathlib import Path

    from .orient import advise, advise_step

    path = args.mesh
    if not Path(path).is_file():
        print(f"text-to-3d-print orient: no such file: {path}", file=sys.stderr)
        return 2
    adv = (advise_step(path) if path.lower().endswith((".step", ".stp"))
           else advise(path))
    print(adv.to_text())
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "preflight":
        return _preflight_main(argv[1:])
    if argv and argv[0] == "orient":
        return _orient_main(argv[1:])

    ap = argparse.ArgumentParser(
        prog="text-to-3d-print",
        description="Describe a part, get back geometry that has been measured, not trusted.",
    )
    ap.add_argument("prompt", nargs="+", help="natural-language description of the part")
    ap.add_argument(
        "--expect",
        type=_parse_size,
        metavar="XxYxZ",
        help="overall size the part is supposed to be, in mm",
    )
    ap.add_argument(
        "--extrusion",
        type=float,
        default=0.42,
        metavar="MM",
        help="nozzle extrusion width; features thinner than this cannot print "
        "(default: %(default)s)",
    )
    ap.add_argument(
        "--outdir",
        metavar="DIR",
        help="where to write the generated STEP/KCL (default: a temp directory)",
    )
    ap.add_argument(
        "--json", action="store_true", help="emit machine-readable findings"
    )
    args = ap.parse_args(argv)

    prompt = " ".join(args.prompt)
    workdir = args.outdir or tempfile.mkdtemp(prefix="text-to-3d-print-")

    result = generate_and_verify(
        prompt,
        workdir=workdir,
        expected_bbox=args.expect,
        extrusion_width=args.extrusion,
    )

    if args.json:
        import json

        payload = json.loads(result.report.to_json())
        if result.orientation:
            payload["orientation"] = result.orientation.as_dict()
        print(json.dumps(payload, indent=2))
    else:
        print(f"generated: {result.part.step_path}")
        if result.part.kcl_path:
            print(f"kcl:       {result.part.kcl_path}")
        print(result.report.to_text())
        if result.orientation:
            print("\nWhich way up:\n")
            print(result.orientation.to_text())

    return 1 if result.report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
