"""Generate, then verify -- the two load-bearing stages, wired together.

speech/text -> Zoo Agent API -> KCL -> Zoo File Format API -> mesh
                                                                |
                                            kcl-assay verification  <- this file
                                                                |
                                              slicer (real machine profile)
                                                                |
                                                toolpath review, human sign-off
                                                                |
                                                      pre-flight gate
                                                                |
                                                           printer

This module owns generation, verification, and the orientation decision.
It deliberately does not slice or send to a printer -- those stages exist
and are proven against real hardware (see forge's tools/slice_h2d.sh and
tools/preflight.py), but wiring them into an installable package that works
against *your* printer and *your* Zoo key is still open.

Orientation earned its place here on 2026-07-30. Three parts in one
afternoon generated correctly, assayed clean, sliced happily, and were about
to print upside down -- one of them would have bridged a 22mm bearing pocket
over open air, ruining the exact surface the bearing presses on. All three
were caught by a human looking at a preview. That is the same class of
failure this project exists to attack, one stage further down: valid
geometry, valid file, wrong setup, nothing measuring it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from kcl_assay.findings import Report
from kcl_assay.verify import Insertion, assay

from .generate import GeneratedPart, ZooCliError, generate
from .orient import OrientationAdvice, advise_step


@dataclass
class GenerateResult:
    part: GeneratedPart
    report: Report
    orientation: OrientationAdvice | None = None

    @property
    def ok(self) -> bool:
        return not self.report.failed


def generate_and_verify(
    prompt: str,
    *,
    zoo_cli: str | None = None,
    workdir: str | Path,
    expected_bbox: tuple[float, float, float] | None = None,
    extrusion_width: float = 0.42,
    insertions: list[Insertion] | None = None,
    check_orientation: bool = True,
) -> GenerateResult:
    """Describe a part, get back geometry that has been measured, not trusted.

    Calls the real Text-to-CAD API, then runs the exact same assay battery
    kcl-assay runs on any other part. "The API returned a file" and "the
    file is something you can print" are different claims -- this function
    answers the second one, not just the first.
    """
    part = generate(prompt, zoo_cli=zoo_cli, workdir=workdir)
    report = assay(
        part.step_path,
        expected_bbox=expected_bbox,
        extrusion_width=extrusion_width,
        insertions=insertions,
    )
    orientation = None
    if check_orientation:
        # Never fatal: a part that cannot be tessellated has already failed
        # the assay above for a better-stated reason, and losing the whole
        # result over an orientation hint would be the wrong trade.
        try:
            orientation = advise_step(part.step_path)
        except Exception:
            orientation = None

    return GenerateResult(part=part, report=report, orientation=orientation)


__all__ = ["generate_and_verify", "GenerateResult", "ZooCliError"]
