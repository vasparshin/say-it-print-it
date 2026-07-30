"""Which way up should this print?

The third stage, and the one that turns "a valid solid" into "a part that
will come off the plate intact". It exists because of three parts in one
afternoon -- a bearing wheel, a retaining cap, and an idler -- that were all
generated correctly, assayed clean, sliced happily, and were about to be
printed upside down. Every one was caught by a human looking at a preview.

That is the same failure this whole project is about, one stage further
down the pipeline. The geometry was right. The file was right. The *setup*
was wrong, and nothing in the chain measured it.

WHAT IT MEASURES
----------------
For each candidate orientation, the total area of downward-facing surface
steeper than the printer can hold up unsupported.

Two exclusions, both of which are the difference between a useful number and
a useless one:

  * The base. A part's own bottom face is entirely downward-facing and rests
    on the build plate. Counting it makes every orientation look equally bad
    and hides the one that matters. This same false positive shipped in
    kcl-assay's `manufacture.overhang` and had to be fixed there too.
  * Shallow slopes. A 30-degree chamfer supports itself.

WHAT IT DOES NOT MEASURE
------------------------
Bridging. A flat roof over a void reads here as a 90-degree overhang, which
is the honest reading: whether a slicer can bridge it depends on the span and
on settings this module cannot see. A large flat-roof number means "look at
this", not "this fails".
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

# Name, rotation axis (None for identity), degrees.
CANDIDATES: list[tuple[str, tuple[int, int, int] | None, float]] = [
    ("as generated", None, 0.0),
    ("flipped 180 about X", (1, 0, 0), 180.0),
    ("on its side, +90 about X", (1, 0, 0), 90.0),
    ("on its side, -90 about X", (1, 0, 0), -90.0),
    ("on its side, +90 about Y", (0, 1, 0), 90.0),
    ("on its side, -90 about Y", (0, 1, 0), -90.0),
]


@dataclass(frozen=True)
class Orientation:
    """One candidate way up, and what it would cost."""

    name: str
    overhang_area: float      # mm^2 of unsupported surface, base excluded
    bed_contact: float        # mm^2 sitting on the plate -- adhesion, roughly
    height: float             # mm; taller is slower and wobblier
    worst_z: float            # mm; how high the worst unsupported surface is

    @property
    def is_identity(self) -> bool:
        return self.name == CANDIDATES[0][0]


@dataclass(frozen=True)
class OrientationAdvice:
    candidates: list[Orientation]
    best: Orientation
    as_generated: Orientation

    @property
    def needs_reorienting(self) -> bool:
        return self.best.name != self.as_generated.name

    @property
    def area_saved(self) -> float:
        return self.as_generated.overhang_area - self.best.overhang_area

    def to_text(self) -> str:
        lines = [
            f"  {'orientation':<26} {'overhang':>10}  {'bed contact':>11}  {'height':>7}"
        ]
        for c in self.candidates:
            mark = "  <-- best" if c is self.best else ""
            lines.append(
                f"  {c.name:<26} {c.overhang_area:>8.0f}mm2  "
                f"{c.bed_contact:>9.0f}mm2  {c.height:>6.1f}mm{mark}"
            )
        lines.append("")
        if not self.needs_reorienting:
            lines.append("Print as generated.")
        else:
            lines.append(f"Print '{self.best.name}'.")
            lines.append(
                f"  As generated it has {self.as_generated.overhang_area:.0f}mm2 of "
                f"unsupported surface, the worst {self.as_generated.worst_z:.1f}mm up."
            )
            lines.append(f"  Reorienting removes {self.area_saved:.0f}mm2 of it.")
        return "\n".join(lines)

    def as_dict(self) -> dict:
        return {
            "needs_reorienting": self.needs_reorienting,
            "best": self.best.name,
            "area_saved_mm2": round(self.area_saved, 1),
            "candidates": [
                {
                    "name": c.name,
                    "overhang_mm2": round(c.overhang_area, 1),
                    "bed_contact_mm2": round(c.bed_contact, 1),
                    "height_mm": round(c.height, 2),
                }
                for c in self.candidates
            ],
        }


def _measure(mesh, max_angle: float, base_tol: float) -> tuple[float, float, float]:
    normals = mesh.face_normals
    areas = mesh.area_faces
    centroids = mesh.triangles_center

    # Overhang angle is measured from vertical: a vertical wall (nz = 0) is
    # 0 degrees, a flat ceiling (nz = -1) is 90. So nz = -sin(theta), and a
    # face is unsupported once theta exceeds the limit. Using cos here
    # inverts the whole scale -- it happens to agree at 45 degrees, which
    # is exactly why it survived until a test used a different angle.
    limit = -math.sin(math.radians(max_angle))
    steep = normals[:, 2] < limit
    on_plate = centroids[:, 2] <= mesh.bounds[0][2] + base_tol

    counted = steep & ~on_plate
    area = float(areas[counted].sum())
    bed = float(areas[steep & on_plate].sum())
    worst_z = float(centroids[counted][:, 2].max()) if counted.any() else 0.0
    return area, bed, worst_z


def advise(
    mesh_path: str | Path,
    *,
    max_angle: float = 45.0,
    base_tol: float = 0.15,
) -> OrientationAdvice:
    """Measure every candidate orientation of a mesh and recommend one.

    `max_angle` is the steepest overhang the printer holds up unsupported,
    measured from vertical -- 45 degrees is the usual safe assumption and the
    one every slicer defaults to.
    """
    import trimesh

    mesh = trimesh.load(str(mesh_path))
    if not isinstance(mesh, trimesh.Trimesh):
        raise ValueError(f"{mesh_path} did not load as a single mesh")

    results: list[Orientation] = []
    for name, axis, degrees in CANDIDATES:
        m = mesh.copy()
        if axis is not None:
            m.apply_transform(
                trimesh.transformations.rotation_matrix(math.radians(degrees), axis)
            )
        m.apply_translation([0, 0, -m.bounds[0][2]])   # sit it back on the plate
        area, bed, worst_z = _measure(m, max_angle, base_tol)
        results.append(
            Orientation(
                name=name,
                overhang_area=area,
                bed_contact=bed,
                height=float(m.extents[2]),
                worst_z=worst_z,
            )
        )

    # Least unsupported area wins; a shorter part breaks the tie, because
    # height costs time and adds wobble for no benefit.
    best = min(results, key=lambda r: (round(r.overhang_area, 1), r.height))
    return OrientationAdvice(candidates=results, best=best, as_generated=results[0])


def advise_step(step_path: str | Path, **kw) -> OrientationAdvice:
    """Same, for a STEP file: tessellate it first.

    Orientation is a question about surfaces, so it is answered on the mesh.
    Going through a triangulation rather than the B-rep also means the answer
    is about the thing the slicer will actually see.
    """
    import tempfile

    from build123d import export_stl
    from kcl_assay.verify import load

    part = load(step_path)
    with tempfile.NamedTemporaryFile(suffix=".stl", delete=False) as tmp:
        stl = Path(tmp.name)
    export_stl(part, str(stl))
    try:
        return advise(stl, **kw)
    finally:
        stl.unlink(missing_ok=True)


__all__ = [
    "advise",
    "advise_step",
    "Orientation",
    "OrientationAdvice",
    "CANDIDATES",
]
