"""Every rule here was a real incident before it was a test.

The pre-flight gate in the project this came from could only be exercised by
pointing it at a printer, which meant its logic was never tested — the one
mismatch that actually cancelled a print was an anecdote in a comment. It is
the first test below.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from say_it_print_it.preflight import check, preflight, requirements

HEADER = """\
; HEADER_BLOCK_START
; total layer number: 47
; nozzle_diameter: 0.6,0.6
; filament_type: PETG
; printer_model: Bambu Lab H2D
; curr_bed_type: Textured PEI Plate
; filament_map: 1,1
; layer_height: 0.2
; HEADER_BLOCK_END
G28
T1
G1 X10 Y10 Z0.2 F3000
T1001
G1 X20 Y20
"""


def gcode(tmp_path: Path, body: str = HEADER) -> Path:
    p = tmp_path / "part.gcode"
    p.write_text(body)
    return p


def telemetry(**over) -> dict:
    """A healthy machine: idle, both nozzles 0.6, PETG loaded."""
    live = {
        "gcode_state": "IDLE",
        "print_error": 0,
        "sdcard": True,
        "nozzle_diameter": 0.6,
        "nozzle_type": "hardened_steel",
        "device": {"nozzle": {"info": [{"id": 0, "diameter": 0.6},
                                       {"id": 1, "diameter": 0.6}]}},
        "ams": {"ams": [{"tray": [{"tray_type": "PETG"}]}]},
    }
    live.update(over)
    return live


def named(pf, name):
    return next(c for c in pf.checks if c.name == name)


# --------------------------------------------------------------------------
# reading the file
# --------------------------------------------------------------------------


def test_requirements_read_the_header(tmp_path):
    want = requirements(gcode(tmp_path))
    assert want["nozzle_diameter"] == "0.6,0.6"
    assert want["filament_type"] == "PETG"
    assert want["printer_model"] == "Bambu Lab H2D"
    assert want["bed_type"] == "Textured PEI Plate"


def test_tools_come_from_the_toolpaths_not_the_header(tmp_path):
    """The profile can claim one thing and the gcode do another."""
    want = requirements(gcode(tmp_path))
    assert want["tools_used"] == [1]  # T1001 is a control code, not a tool change


# --------------------------------------------------------------------------
# the incident this gate exists for
# --------------------------------------------------------------------------


def test_a_job_aimed_at_the_wrong_nozzle_is_refused(tmp_path):
    """Sliced for 0.6mm, assigned to T1, and T1 is the 0.4mm nozzle.

    The printer caught this one by cancelling at 68C. The point of the gate
    is that nothing should have reached the printer to be cancelled.
    """
    live = telemetry(device={"nozzle": {"info": [{"id": 0, "diameter": 0.6},
                                                 {"id": 1, "diameter": 0.4}]}})
    pf = check(requirements(gcode(tmp_path)), live)
    c = named(pf, "extruder matches its nozzle")
    assert c.ok is False
    assert pf.refused
    assert "0.4mm nozzle" in c.detail and "sliced for [0.6]mm" in c.detail


def test_the_matching_case_is_not_refused(tmp_path):
    pf = check(requirements(gcode(tmp_path)), telemetry())
    assert named(pf, "extruder matches its nozzle").ok is True
    assert not pf.refused


# --------------------------------------------------------------------------
# machine state
# --------------------------------------------------------------------------


@pytest.mark.parametrize("state", ["RUNNING", "PAUSE", "PREPARE", "SLICING"])
def test_a_job_in_progress_blocks(tmp_path, state):
    pf = check(requirements(gcode(tmp_path)), telemetry(gcode_state=state))
    assert named(pf, "no job in progress").ok is False
    assert pf.refused


def test_a_previous_failure_does_not_block(tmp_path):
    """FAILED persists after a cancel. Blocking on it made a finished
    failure look like a broken machine — that was the check being wrong."""
    pf = check(requirements(gcode(tmp_path)), telemetry(gcode_state="FAILED"))
    assert named(pf, "no job in progress").ok is True
    assert not pf.refused


def test_an_active_error_blocks(tmp_path):
    pf = check(requirements(gcode(tmp_path)), telemetry(print_error=117473298))
    assert named(pf, "no active error").ok is False
    assert pf.refused


def test_no_storage_blocks(tmp_path):
    """Upload has nowhere to land without it."""
    pf = check(requirements(gcode(tmp_path)), telemetry(sdcard=False))
    assert named(pf, "storage present").ok is False


def test_silence_from_the_printer_blocks(tmp_path):
    pf = check(requirements(gcode(tmp_path)), {})
    assert pf.refused
    assert named(pf, "telemetry").ok is False


def test_a_file_for_another_printer_blocks(tmp_path):
    body = HEADER.replace("Bambu Lab H2D", "Bambu Lab X1 Carbon")
    pf = check(requirements(gcode(tmp_path, body)), telemetry())
    assert named(pf, "printer model").ok is False


# --------------------------------------------------------------------------
# the three states, and why unknown is not a pass
# --------------------------------------------------------------------------


def test_missing_nozzle_info_is_unknown_not_ok(tmp_path):
    """The machine cannot answer, so neither can the gate."""
    pf = check(requirements(gcode(tmp_path)), telemetry(device={}))
    assert named(pf, "nozzles read from the printer").ok is None
    assert named(pf, "extruder matches its nozzle").ok is False  # T1 unknown
    assert pf.unknowns


def test_the_build_plate_is_unknown_but_never_blocks(tmp_path):
    """It is genuinely not in telemetry. A check that can never pass would
    only train you to override it."""
    pf = check(requirements(gcode(tmp_path)), telemetry())
    c = named(pf, "build plate")
    assert c.ok is None and c.blocking is False
    assert not pf.refused
    assert "READY, with" in pf.to_text()


def test_wrong_filament_loaded_is_reported(tmp_path):
    live = telemetry(ams={"ams": [{"tray": [{"tray_type": "PLA"}]}]})
    pf = check(requirements(gcode(tmp_path)), live)
    assert named(pf, "filament available").ok is False


def test_filament_in_the_external_spool_counts(tmp_path):
    live = telemetry(ams={}, vt_tray={"tray_type": "PETG"})
    pf = check(requirements(gcode(tmp_path)), live)
    assert named(pf, "filament available").ok is True


# --------------------------------------------------------------------------
# the wrapper
# --------------------------------------------------------------------------


def test_preflight_accepts_supplied_telemetry(tmp_path):
    pf = preflight(gcode(tmp_path), live=telemetry())
    assert not pf.refused
    assert pf.to_dict()["refused"] is False


def test_preflight_without_telemetry_or_config_says_so(tmp_path, monkeypatch):
    for var in ("BAMBU_PRINTER_IP", "BAMBU_PRINTER_ACCESS_CODE", "BAMBU_PRINTER_SERIAL"):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(RuntimeError, match="BAMBU_PRINTER_IP"):
        preflight(gcode(tmp_path))
