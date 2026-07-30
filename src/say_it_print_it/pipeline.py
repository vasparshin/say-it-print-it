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

This module owns the first two boxes after generation. It deliberately
does not slice or send to a printer -- those stages already exist and are
proven against real hardware (see forge's tools/slice.sh and
tools/preflight.py), but wiring them into an installable package that
works against *your* printer and *your* Zoo key, not just the ones this was
built against, is still open. Generation and verification are the two
stages this package can honestly claim work end to end right now.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from kcl_assay.findings import Report
from kcl_assay.verify import Insertion, assay

from .generate import GeneratedPart, ZooCliError, generate


@dataclass
class GenerateResult:
    part: GeneratedPart
    report: Report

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
    return GenerateResult(part=part, report=report)


__all__ = ["generate_and_verify", "GenerateResult", "ZooCliError"]
