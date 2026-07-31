"""Refuse to start a print whose requirements do not match the machine.

Written because I started one that did not. A part was sliced for a 0.6mm
nozzle and assigned to extruder 1, which on that machine is the 0.4mm left
nozzle. I read the telemetry, saw `nozzle_diameter 0.6`, decided it matched,
and published the start command anyway. It heated to 68C and cancelled.

The failure was not the mismatch — the printer caught that correctly. The
failure was that a human eyeballing two numbers was the only thing standing
between a chat message and a heated machine. This makes the check mechanical
and gives it a veto.

Same principle as the assay stages before it: measure the artifact, compare
it against what has to be true of it, and report the consequence rather than
a boolean.

The split here is deliberate and is the one thing this version has that the
script it came from did not. `requirements()` reads a file. `check()` is
pure: requirements in, telemetry in, findings out. `fetch_telemetry()` is the
only part that needs a printer on the network. That means every rule in here
is testable against fabricated telemetry — including the exact mismatch that
caused the cancelled print, which is now a test rather than an anecdote.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

# Which physical side each nozzle id sits on. Only ever used for the wording
# of a finding — every decision below is made on diameters read from the
# machine, because the one time the mapping was hardcoded it was hardcoded
# backwards and the "fix" aimed a 0.6mm job at the 0.4mm nozzle.
DEFAULT_NOZZLE_SIDES = {0: "left", 1: "right"}

BUSY_STATES = ("RUNNING", "PAUSE", "PREPARE", "SLICING")

_HEADER_KEYS = {
    "nozzle_diameter": "nozzle_diameter",
    "filament_type": "filament_type",
    "printer_model": "printer_model",
    "curr_bed_type": "bed_type",
    "filament_map": "filament_map",
    "total layer number": "layers",
    "layer_height": "layer_height",
}


@dataclass
class Check:
    """One requirement, and whether the machine satisfies it.

    `ok is None` means the printer cannot answer — which is a third state,
    not a pass. A check that cannot be determined must not be allowed to look
    like one that passed.
    """

    name: str
    ok: bool | None
    detail: str
    blocking: bool = True


@dataclass
class Preflight:
    checks: list[Check] = field(default_factory=list)

    def add(self, *a, **kw) -> None:
        self.checks.append(Check(*a, **kw))

    @property
    def blockers(self) -> list[Check]:
        return [c for c in self.checks if c.blocking and c.ok is False]

    @property
    def unknowns(self) -> list[Check]:
        return [c for c in self.checks if c.ok is None]

    @property
    def refused(self) -> bool:
        return bool(self.blockers)

    def to_text(self) -> str:
        lines = ["PRE-FLIGHT"]
        for c in self.checks:
            mark = {True: "ok   ", False: "BLOCK", None: "?    "}[c.ok]
            lines.append(f"  {mark}  {c.name}: {c.detail}")
        if self.blockers:
            lines.append(f"\nREFUSED — {len(self.blockers)} blocker(s). Nothing sent.")
        elif self.unknowns:
            lines.append(
                f"\nREADY, with {len(self.unknowns)} thing(s) the printer cannot "
                "tell me. Those need a human yes."
            )
        else:
            lines.append("\nREADY — every requirement verified against the machine.")
        return "\n".join(lines)

    def to_dict(self) -> dict:
        return {"checks": [asdict(c) for c in self.checks], "refused": self.refused}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=1)


def requirements(path: str | Path) -> dict:
    """What this gcode file needs to be true of the printer.

    Two passes on purpose. The header carries what the slicer *intended*; the
    body carries which extruder the toolpaths actually select, and when those
    two disagree the toolpaths are the authoritative answer — a profile can
    claim one thing and the gcode do another.
    """
    path = Path(path)
    want: dict = {}
    with path.open(errors="replace") as fh:
        for line in fh:
            if not line.startswith(";"):
                continue
            m = re.match(r";\s*([A-Za-z_ ]+?)\s*[:=]\s*(.+)", line)
            if m and m.group(1).strip() in _HEADER_KEYS:
                want.setdefault(_HEADER_KEYS[m.group(1).strip()], m.group(2).strip())

    tools = set()
    with path.open(errors="replace") as fh:
        for line in fh:
            m = re.match(r"^T(\d+)\s*$", line.strip())
            # T1001 and friends are Bambu control codes, not tool changes.
            if m and int(m.group(1)) < 16:
                tools.add(int(m.group(1)))
    want["tools_used"] = sorted(tools)
    return want


def _wanted_diameters(want: dict) -> set[float]:
    return {
        float(w.strip())
        for w in str(want.get("nozzle_diameter", "")).split(",")
        if w.strip()
    }


def _loaded_filaments(live: dict) -> set[str]:
    loaded = set()
    ams = live.get("ams", {})
    if isinstance(ams, dict):
        for unit in ams.get("ams", []) or []:
            for tray in unit.get("tray", []) or []:
                if tray.get("tray_type"):
                    loaded.add(str(tray["tray_type"]).upper())
    vt = live.get("vt_tray")
    if isinstance(vt, dict) and vt.get("tray_type"):
        loaded.add(str(vt["tray_type"]).upper())
    return loaded


def check(want: dict, live: dict, nozzle_sides: dict | None = None,
          model_suffix: str = "h2d") -> Preflight:
    """Compare a file's requirements against live telemetry. Pure."""
    sides = DEFAULT_NOZZLE_SIDES if nozzle_sides is None else nozzle_sides
    pf = Preflight()

    if not live:
        pf.add("telemetry", False, "no report from the printer")
        return pf

    # `gcode_state` is as much "outcome of the last job" as a live state:
    # FAILED persists after a cancel until the next job starts. Blocking on
    # anything-but-IDLE made a previous failure look like a broken machine,
    # which was the check being dumb rather than the printer. What must block
    # is a job in progress, because starting over one is a real collision.
    state = live.get("gcode_state")
    busy = state in BUSY_STATES
    pf.add(
        "no job in progress",
        not busy,
        f"state {state}"
        + ("" if not busy else " — a print is already underway")
        + ("" if state != "FAILED" else " (the last job failed; not a blocker on its own)"),
    )

    err = live.get("print_error", 0)
    pf.add("no active error", not err, f"print_error {err}")
    pf.add(
        "storage present",
        bool(live.get("sdcard")),
        f"sdcard {live.get('sdcard')} — upload has nowhere to land without it",
    )

    model = str(want.get("printer_model", "?"))
    pf.add("printer model", model.lower().endswith(model_suffix),
           f"file targets {model!r}")

    # Telemetry reports the ACTIVE nozzle only, so this can confirm a match
    # but cannot by itself prove the other nozzle is different — which is
    # exactly the hole the cancelled print fell through.
    want_noz = str(want.get("nozzle_diameter", ""))
    live_noz = live.get("nozzle_diameter")
    noz_ok = (
        str(live_noz) in [w.strip() for w in want_noz.split(",")] if live_noz else None
    )
    pf.add(
        "nozzle diameter",
        noz_ok,
        f"file wants {want_noz or '?'}, printer reports active {live_noz} "
        f"({live.get('nozzle_type')})",
    )

    # Extruder assignment — the thing that actually went wrong, and the check
    # that has to BLOCK rather than merely mention it. Diameters come from
    # `device.nozzle.info`, per nozzle id, and tool Tn selects nozzle id n.
    dev_noz = ((live.get("device") or {}).get("nozzle") or {}).get("info") or []
    by_tool = {
        int(n["id"]): {
            "nozzle_diameter": float(n["diameter"]),
            "position": sides.get(int(n["id"]), "?"),
        }
        for n in dev_noz
        if n.get("diameter") is not None
    }
    if by_tool:
        pf.add("nozzles read from the printer", True,
               ", ".join(f"T{t}={e['position']} {e['nozzle_diameter']}mm"
                         for t, e in sorted(by_tool.items())))
    else:
        pf.add("nozzles read from the printer", None,
               "device.nozzle.info absent — cannot verify per-nozzle diameters")

    wanted = _wanted_diameters(want)
    tools = want.get("tools_used", [])
    if not tools:
        pf.add("extruder assignment", None,
               "could not determine which extruder the toolpaths select")
    else:
        problems, described = [], []
        for t in tools:
            e = by_tool.get(t)
            if not e:
                problems.append(f"T{t} is not a known extruder")
                continue
            described.append(f"T{t}={e['position']} {e['nozzle_diameter']}mm")
            if wanted and e["nozzle_diameter"] not in wanted:
                problems.append(
                    f"T{t} is the {e['position']} {e['nozzle_diameter']}mm nozzle "
                    f"but the file is sliced for {sorted(wanted)}mm"
                )
        pf.add(
            "extruder matches its nozzle",
            not problems,
            "; ".join(problems)
            if problems
            else f"{', '.join(described)}, sliced for {sorted(wanted)}mm "
                 f"(filament_map {want.get('filament_map') or '?'})",
        )

    want_fil = {
        f.strip().upper()
        for f in str(want.get("filament_type", "")).replace(";", ",").split(",")
        if f.strip()
    }
    loaded = _loaded_filaments(live)
    pf.add(
        "filament available",
        bool(want_fil & loaded) if want_fil and loaded else None,
        f"file wants {sorted(want_fil) or '?'}, printer has {sorted(loaded) or 'none reported'}",
    )

    # Genuinely not in telemetry: plate_id is the plate index inside the 3MF,
    # not which sheet is clipped to the bed. Non-blocking, because a check
    # that cannot ever pass would just train you to override it.
    pf.add(
        "build plate",
        None,
        f"file wants {want.get('bed_type', '?')!r}; the printer does not report "
        "which sheet is fitted, so this needs your eyes",
        blocking=False,
    )
    return pf


def fetch_telemetry(ip: str, access_code: str, serial: str, timeout: int = 30) -> dict:
    """Ask a Bambu printer for a full status push over MQTT.

    The only part of this module that needs a printer. Kept apart so every
    rule above can be tested without one.
    """
    import ssl
    import threading
    import time

    import paho.mqtt.client as mqtt

    got, payloads = threading.Event(), []

    def on_connect(c, u, f, rc, props=None):
        c.subscribe(f"device/{serial}/report")
        c.publish(
            f"device/{serial}/request",
            json.dumps({"pushing": {"sequence_id": "0", "command": "pushall"}}),
        )

    def on_message(c, u, m):
        payloads.append(m.payload)
        got.set()

    cl = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    cl.username_pw_set("bblp", access_code)
    cl.tls_set(cert_reqs=ssl.CERT_NONE, tls_version=ssl.PROTOCOL_TLS_CLIENT)
    cl.tls_insecure_set(True)
    cl.on_connect, cl.on_message = on_connect, on_message
    cl.connect(ip, 8883, timeout)
    cl.loop_start()
    got.wait(timeout)
    time.sleep(3)
    cl.loop_stop()
    cl.disconnect()

    merged: dict = {}
    for raw in payloads:
        try:
            merged.update(json.loads(raw).get("print", {}))
        except Exception:
            pass
    return merged


def preflight(gcode: str | Path, live: dict | None = None, **kw) -> Preflight:
    """Read a gcode file's requirements and check them against a machine.

    Pass `live` to check against telemetry you already have (or fabricated
    telemetry, in a test). Omit it and the printer is read from
    `BAMBU_PRINTER_IP`, `BAMBU_PRINTER_ACCESS_CODE` and
    `BAMBU_PRINTER_SERIAL`.
    """
    import os

    want = requirements(gcode)
    if live is None:
        try:
            live = fetch_telemetry(
                os.environ["BAMBU_PRINTER_IP"],
                os.environ["BAMBU_PRINTER_ACCESS_CODE"],
                os.environ["BAMBU_PRINTER_SERIAL"],
            )
        except KeyError as exc:
            raise RuntimeError(
                f"no telemetry supplied and {exc.args[0]} is not set — "
                "pass live=... or set BAMBU_PRINTER_IP / _ACCESS_CODE / _SERIAL"
            ) from None
    return check(want, live, **kw)
