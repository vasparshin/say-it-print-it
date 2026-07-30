"""Wrap `zoo ml text-to-cad export` -- the Agent/Text-to-CAD API stage.

This is the first heavy stage in the README's pipeline diagram: a spoken or
typed description goes in, real geometry comes out. It is a thin subprocess
wrapper on purpose -- the value this project adds is not reimplementing
Zoo's generation, it is refusing to trust the result until it has been
measured (that is `pipeline.py`'s job, one door down).
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


class ZooCliError(RuntimeError):
    """The `zoo` CLI itself failed -- distinct from a geometry problem.

    Same reasoning as kcl-assay's ZooCliError: a CLI failure means there is
    no file to verify yet, so it isn't a Report-shaped result.
    """


@dataclass
class GeneratedPart:
    step_path: Path
    kcl_path: Path | None
    prompt: str
    stdout: str


def _find_zoo_cli() -> str:
    for candidate in ("zoo", "/tmp/zoo_cli"):
        if shutil.which(candidate):
            return candidate
        if Path(candidate).is_file():
            return candidate
    raise ZooCliError(
        "no zoo CLI found on PATH or at /tmp/zoo_cli -- install it, or pass "
        "zoo_cli= explicitly"
    )


def generate(
    prompt: str,
    *,
    zoo_cli: str | None = None,
    workdir: str | Path,
    also_kcl: bool = True,
) -> GeneratedPart:
    """Turn a natural-language prompt into a STEP file via Text-to-CAD.

    Runs `zoo ml text-to-cad export --output-format=step` against the real
    API. If `also_kcl` is set (the default), also exports the KCL source
    alongside the STEP -- this is what lets a follow-up tweak go through
    kcl-assay's `edit` path (edit the KCL, not regenerate from scratch)
    instead of re-rolling the whole part for a small change.

    Raises ZooCliError on any CLI failure. There is nothing to verify yet
    at that point, so this is not folded into a Report.
    """
    cli = zoo_cli or _find_zoo_cli()
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)

    step_proc = subprocess.run(
        [cli, "ml", "text-to-cad", "export", "--output-format=step",
         "--output-dir", str(workdir), prompt],
        capture_output=True,
        text=True,
    )
    if step_proc.returncode != 0:
        raise ZooCliError(
            f"`zoo ml text-to-cad export` failed (exit {step_proc.returncode}):\n"
            f"{step_proc.stderr or step_proc.stdout}"
        )

    step_candidates = sorted(workdir.glob("*.step"))
    if not step_candidates:
        raise ZooCliError(
            f"text-to-cad reported success but no .step file appeared in {workdir}"
        )
    step_path = step_candidates[-1]

    kcl_path = None
    if also_kcl:
        kcl_proc = subprocess.run(
            [cli, "ml", "text-to-cad", "export", "--output-format=kcl",
             "--output-dir", str(workdir), prompt],
            capture_output=True,
            text=True,
        )
        if kcl_proc.returncode == 0:
            kcl_candidates = sorted(workdir.glob("*.kcl"))
            if kcl_candidates:
                kcl_path = kcl_candidates[-1]
        # A failure here is not fatal -- the STEP already exists and is the
        # thing that gets verified. Losing the editable KCL just means a
        # follow-up tweak has to regenerate from scratch instead of using
        # kcl-assay's `edit` path.

    return GeneratedPart(
        step_path=step_path,
        kcl_path=kcl_path,
        prompt=prompt,
        stdout=step_proc.stdout,
    )
