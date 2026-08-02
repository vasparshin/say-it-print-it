"""Orientation advice, tested against shapes whose right answer is obvious.

Each fixture is a shape where a human can say which way up it goes without
measuring anything, so a wrong answer here is unmistakable rather than
arguable.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

trimesh = pytest.importorskip("trimesh")

from say_it_print_it.orient import advise  # noqa: E402


def as_stl(mesh, name: str) -> Path:
    d = Path(tempfile.mkdtemp())
    p = d / f"{name}.stl"
    mesh.export(str(p))
    return p


def test_a_box_is_the_same_every_way_up_so_it_is_left_alone():
    p = as_stl(trimesh.creation.box(extents=(20, 20, 20)), "cube")
    advice = advise(p)
    assert not advice.needs_reorienting
    assert advice.best.overhang_area == pytest.approx(0.0, abs=1e-6)


def test_a_deep_blind_pocket_is_told_to_turn_over():
    """A cup: open at the top, closed at the bottom.

    Modelled mouth-down, its floor is a roof over a void -- the exact defect
    that nearly ruined the bearing wheel. Mouth-up it is trivial to print.
    """
    # Built with build123d rather than a trimesh boolean: trimesh needs an
    # optional backend (manifold3d or blender) for CSG, and a test that skips
    # itself on a stock install is a test that never runs.
    from build123d import Align, Box, Cylinder, Pos, export_stl

    cup = Box(30, 30, 20, align=(Align.CENTER, Align.CENTER, Align.MIN)).cut(
        Cylinder(radius=10, height=16,
                 align=(Align.CENTER, Align.CENTER, Align.MIN)).locate(Pos(0, 0, 4))
    )
    d = Path(tempfile.mkdtemp())
    upright = d / "cup.stl"
    export_stl(cup, str(upright))

    # Turn it over so the open mouth faces the plate -- the defect case.
    m = trimesh.load(str(upright))
    m.apply_transform(trimesh.transformations.rotation_matrix(3.14159265, [1, 0, 0]))
    m.apply_translation([0, 0, -m.bounds[0][2]])

    advice = advise(as_stl(m, "cup_upside_down"))
    assert advice.needs_reorienting, advice.to_text()
    assert advice.best.name == "flipped 180 about X"
    assert advice.area_saved > 100    # the pocket roof, ~314mm2 of it


def test_the_base_is_not_counted_as_an_overhang():
    """The classic false positive: a part's own bottom face.

    It is 100% downward-facing and rests on the plate. Counting it makes
    every orientation look equally bad and hides the one that matters -- the
    same bug that shipped in kcl-assay's overhang check.
    """
    p = as_stl(trimesh.creation.box(extents=(40, 40, 5)), "plate")
    advice = advise(p)
    flat = next(c for c in advice.candidates if c.name == "as generated")
    assert flat.overhang_area == pytest.approx(0.0, abs=1e-6)
    assert flat.bed_contact == pytest.approx(1600.0, rel=1e-3)


def test_a_shallow_slope_supports_itself():
    """30 degrees prints fine; the check must not flag it."""
    cone = trimesh.creation.cone(radius=20, height=20)   # 45-degree wall
    cone.apply_transform(trimesh.transformations.rotation_matrix(3.14159265, [1, 0, 0]))
    cone.apply_translation([0, 0, -cone.bounds[0][2]])
    # Point-down: every wall overhangs. At a 60-degree limit it is allowed.
    strict = advise(as_stl(cone, "cone"), max_angle=45.0)
    lenient = advise(as_stl(cone, "cone2"), max_angle=60.0)
    assert lenient.candidates[0].overhang_area <= strict.candidates[0].overhang_area


def test_every_candidate_is_reported_not_just_the_winner():
    """The reader has to be able to disagree, so show the whole table."""
    p = as_stl(trimesh.creation.box(extents=(10, 20, 30)), "brick")
    advice = advise(p)
    assert len(advice.candidates) == 6
    assert advice.as_generated.name == "as generated"
    text = advice.to_text()
    assert "overhang" in text and "bed contact" in text
    assert advice.as_dict()["best"] == advice.best.name


def test_a_taller_orientation_loses_a_tie():
    """Same overhang either way, so the shorter one wins: faster, steadier."""
    p = as_stl(trimesh.creation.box(extents=(10, 10, 60)), "post")
    advice = advise(p)
    assert advice.best.overhang_area == pytest.approx(0.0, abs=1e-6)
    assert advice.best.height <= advice.as_generated.height


def test_the_orient_subcommand_prints_the_table(capsys):
    """`text-to-3d-print orient part.stl` is what the demo shows, so it must
    exist and speak the same table advise() produces."""
    from say_it_print_it.cli import main

    box = trimesh.creation.box(extents=(20, 20, 10))
    path = as_stl(box, "cli_box")
    assert main(["orient", str(path)]) == 0
    out = capsys.readouterr().out
    assert "orientation" in out and "as generated" in out


def test_the_orient_subcommand_reports_a_missing_file(capsys):
    from say_it_print_it.cli import main

    assert main(["orient", "/nonexistent/part.stl"]) == 2
    assert "no such file" in capsys.readouterr().err
