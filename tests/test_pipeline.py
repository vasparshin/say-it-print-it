"""Tests for the generate-then-verify pipeline.

Same approach as kcl-assay's own test_edit.py: a fake `zoo` script stands
in for the real CLI, so the suite tests this project's own control flow
(does a generation failure raise instead of faking a report? does a
successful generation actually get run through the real assay battery?)
without depending on network access or a live Zoo account.
"""

from __future__ import annotations

import stat
import textwrap
from pathlib import Path

import pytest
from build123d import Align, Cylinder, export_step

from say_it_print_it.generate import ZooCliError, generate
from say_it_print_it.pipeline import generate_and_verify


def _fake_zoo(tmp_path: Path, behavior: str) -> Path:
    script = tmp_path / "fake_zoo"
    step_source = tmp_path / "fixture_part.step"

    part = Cylinder(radius=10, height=5, align=(Align.CENTER, Align.CENTER, Align.MIN))
    export_step(part, str(step_source))

    if behavior == "success":
        body = f"""#!/bin/sh
        # args: ml text-to-cad export --output-format=<fmt> --output-dir <dir> <prompt...>
        case "$4" in
            --output-format=step)
                cp "{step_source}" "$6/generated.step"
                exit 0
                ;;
            --output-format=kcl)
                echo "// generated kcl placeholder" > "$6/generated.kcl"
                exit 0
                ;;
        esac
        exit 1
        """
    elif behavior == "fails":
        body = """#!/bin/sh
        echo "internal server error" >&2
        exit 1
        """
    else:
        raise ValueError(behavior)

    script.write_text(textwrap.dedent(body))
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return script


def test_generate_success_returns_step_and_kcl(tmp_path):
    zoo = _fake_zoo(tmp_path, "success")
    out = tmp_path / "out"

    part = generate("a 2x4 lego brick", zoo_cli=str(zoo), workdir=out)

    assert part.step_path.exists()
    assert part.step_path.suffix == ".step"
    assert part.kcl_path is not None
    assert part.kcl_path.exists()


def test_generate_failure_raises(tmp_path):
    zoo = _fake_zoo(tmp_path, "fails")
    out = tmp_path / "out"

    with pytest.raises(ZooCliError, match="internal server error"):
        generate("a 2x4 lego brick", zoo_cli=str(zoo), workdir=out)


def test_generate_and_verify_runs_the_real_assay(tmp_path):
    """The whole point of this package: a generated part is judged by the
    same standard as any hand-written one, not trusted because the API
    call succeeded."""
    zoo = _fake_zoo(tmp_path, "success")
    out = tmp_path / "out"

    # Fixture is a 20x20x5mm cylinder (radius 10, height 5). Deliberately
    # expect the wrong size so dimension.bbox has something real to catch --
    # proving the check actually compares against the geometry rather than
    # always passing.
    result = generate_and_verify(
        "a 2x4 lego brick", zoo_cli=str(zoo), workdir=out, expected_bbox=(15, 15, 5)
    )

    checks = {f.check for f in result.report.findings}
    assert "solid.count" in checks
    assert "dimension.bbox" in checks
    assert result.report.failed
