"""SUPERSEDED by the BetterCad model (case.bcad, built by bettercad/build_case.py); kept for reference.

3D-printable two-part case for the Proto 1 carrier board (kicad/amp_board/rev_a/guitar_amp.kicad_pcb).

Requires CadQuery:  pip install cadquery
Run:                python3 enclosure/gen_case.py [path/to/board.step]

Coordinates: X = KiCad X, Y = -KiCad Y (same as KiCad's STEP export), Z = 0 at the
underside of the case floor. All positions below were measured from the PCB file and
its STEP export (kicad-cli pcb export step), so if parts move in placement.py, update them.

Parts written next to this script:
  case_bottom.stl   floor, standoffs, lower walls (print floor-down)
  case_lid.stl      top, upper walls, screw pillars, VOL knob well (print top-face-down)
  case_buttons.stl  two plungers for the PRESET UP/DOWN switches (print cap-down)
  case_assembly.step  everything (plus the board, if a board STEP was given)

Assembly: drop the plungers into the lid holes, lower the board into the bottom shell
(guitar jack nose into the half-hole), put the lid on, and fit 4 x M3x16 screws from
underneath: through the floor and the PCB holes, into the lid pillars (self-tapping into
2.6 mm pilot holes, or swap PILLAR_HOLE to 4.0 for M3 heat-set inserts).
"""
import os
import sys

import cadquery as cq

HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------- board-derived geometry (KiCad X, -KiCad Y) ----------------
PCB_T = 1.6
HOLES = [(63.5, -53.5), (144.5, -53.5), (63.5, -106.5), (144.5, -106.5)]   # M3 mounting holes
JACK_Y, JACK_Z = -79.61, 9.52          # J2 6.35 mm jack axis (Z above PCB underside)
JACK_FLANGE_X = 53.68                  # J2's housing starts here (tapered); its 11 x 12.8 mm nose is in front
PHONES_X, PHONES_Z = 132.0, 4.09       # J3 3.5 mm jack axis, nose at Y = -47.7
USBC_Y, USBC_Z = -96.45, 3.22          # J1 USB-C centre, flush with the right board edge
DAISY_USB_Y = -80.9                    # Daisy Seed USB-C, measured from a photo of the printed case (+-0.5 mm)
POT = (71.8, -96.9)                    # RV1 shaft; bushing top at 9.3, shaft top at 21.3
LED = (85.25, -96.75)                  # D3 5 mm LED; dome top at 13.2
BUTTONS = [(94.05, -95.45), (94.05, -103.75)]   # SW1 (UP), SW2 (DOWN); actuator top 5.8

# ---------------- case parameters ----------------
WALL = 2.2
FLOOR = 2.0
STANDOFF = 4.0                         # clearance under the PCB for THT leads (longest: 2.6)
CORNER_R = 3.0
LID_T = 2.0
HEADROOM = 26.5 - (FLOOR + STANDOFF)   # PCB underside to lid ceiling (jack top is at 17.3); +2.5 mm so the
                                       # Daisy USB-C plug slot keeps 2.6 mm of lid above it

# Inner cavity. Left: wall sits right in front of J2's flange. Top: just past J3's nose.
# Right: 0.5 mm past the USB-C. Bottom: clears the ESP32 antenna (overhangs to Y = -116.44).
IX0, IX1 = JACK_FLANGE_X - 0.08, 148.5
IY0, IY1 = -117.0, -47.5

Z_PCB = FLOOR + STANDOFF               # PCB underside
Z_PCB_TOP = Z_PCB + PCB_T
Z_CEIL = Z_PCB + HEADROOM              # lid inner ceiling
Z_TOP = Z_CEIL + LID_T
Z_SPLIT = Z_PCB + JACK_Z               # split plane goes through the guitar jack axis

# Daisy Seed USB-C. The Seed sits on 8.5 mm female sockets plus the ~2.5 mm plastic spacer of its own
# male pins. Measured from a photo of the first print, the shell centre is at ~22.1 mm (+-0.5 mm).
DAISY_USB = True
SOCKET_H, PIN_SPACER = 8.5, 2.5
USBC_SHELL_H = 3.2                     # USB-C receptacle shell height, top-mounted on the Seed
DAISY_USB_Z = Z_PCB + PCB_T + SOCKET_H + PIN_SPACER + PCB_T + USBC_SHELL_H / 2 + 0.3   # +0.3: fitted to the photo
DAISY_USB_W, DAISY_USB_H = 13.0, 7.6   # room for a cable plug with its overmold (J1's slot is 12.6 x 7.0)

POT_WELL_R = 8.0                       # knob well at its floor (use a knob of 14 mm diameter or less)
POT_FLARE_RX, POT_FLARE_RY = 12.0, 12.0  # well opening at the lid surface: a 24 mm circle (was 16 mm)
POT_FLARE_DX = -2.5                    # opening shifted away from the LED tube (13.45 mm to the right of the shaft)
POT_FLARE_DY = -4.0                    # and away from the Daisy Seed above the pot: that side of the well stays vertical
POT_WELL_FLOOR = Z_PCB + 10.0          # underside of the well floor (bushing top +0.7)
POT_WELL_WALL = 1.2
PILLAR_R = 3.25
PILLAR_HOLE = 2.6                      # M3 self-tapping pilot; 4.0 for heat-set inserts
PILLAR_WALL_GAP = 1.5                  # min. gap between a lid pillar and the bottom shell's wall below the split
                                       # (the USB-C side pillars were 0.75 mm off it and jammed when the halves shifted)
JACK_HOLE_R = 7.1                      # guitar jack nose hole (was 6.6: too tight on the first print)
# (no locating lip: it printed in mid-air, and the four screws line the halves up)


def rbox(x0, x1, y0, y1, z0, z1, r=0.0):
    w = (cq.Workplane("XY").workplane(offset=z0)
         .center((x0 + x1) / 2, (y0 + y1) / 2).rect(x1 - x0, y1 - y0).extrude(z1 - z0))
    return w.edges("|Z").fillet(r) if r > 0 else w


def cyl(r, h, base, direction=(0, 0, 1)):
    return cq.Workplane("XY").add(cq.Solid.makeCylinder(r, h, cq.Vector(*base), cq.Vector(*direction)))


def cone(r1, r2, h, base):
    return cq.Workplane("XY").add(cq.Solid.makeCone(r1, r2, h, cq.Vector(*base), cq.Vector(0, 0, 1)))


def flare(r0, z0, z1, rx, ry):
    """Pot well: circle of radius r0 around the shaft at z0, lofted to an rx x ry oval at z1."""
    px, py = POT
    return (cq.Workplane("XY").workplane(offset=z0).center(px, py).circle(r0)
            .workplane(offset=z1 - z0).center(POT_FLARE_DX, POT_FLARE_DY).ellipse(rx, ry).loft(combine=True))


def wall_slot_x(y, z, width, height, r, x0, x1):
    """Rounded rectangular hole through a wall normal to X."""
    b = cq.Workplane("XY").box(x1 - x0, width, height).translate(((x0 + x1) / 2, y, z))
    return b.edges("|X").fillet(r)


OX0, OX1, OY0, OY1 = IX0 - WALL, IX1 + WALL, IY0 - WALL, IY1 + WALL
IN_R = max(CORNER_R - WALL, 0.5)


def openings():
    """Holes shared by both halves of the wall."""
    cut = cyl(JACK_HOLE_R, 12, (IX0 - 10, JACK_Y, Z_SPLIT), (1, 0, 0))            # guitar jack nose
    cut = cut.union(cyl(4.0, 10, (PHONES_X, IY1 - 1, Z_PCB + PHONES_Z), (0, 1, 0)))  # phones plug
    cut = cut.union(wall_slot_x(USBC_Y, Z_PCB + USBC_Z, 12.6, 7.0, 2.5, IX1 - 1, OX1 + 1))
    if DAISY_USB:
        cut = cut.union(wall_slot_x(DAISY_USB_Y, DAISY_USB_Z, DAISY_USB_W, DAISY_USB_H, 2.5, IX1 - 1, OX1 + 1))
    return cut


def bottom():
    b = rbox(OX0, OX1, OY0, OY1, 0, Z_SPLIT, CORNER_R)
    b = b.cut(rbox(IX0, IX1, IY0, IY1, FLOOR, Z_SPLIT + 1, IN_R))
    for x, y in HOLES:
        b = b.union(cyl(3.5, STANDOFF + 0.5, (x, y, FLOOR - 0.5)))
        b = b.cut(cyl(1.7, Z_PCB + 1, (x, y, -0.5)))         # M3 clearance
        b = b.cut(cyl(3.1, 3.0 + 0.5, (x, y, -0.5)))         # counterbore for the screw head
    # four rubber-foot dimples
    for x, y in [(OX0 + 9, OY0 + 9), (OX1 - 9, OY0 + 9), (OX0 + 9, OY1 - 9), (OX1 - 9, OY1 - 9)]:
        b = b.cut(cyl(4.2, 0.6, (x, y, -0.1)))
    return b.cut(openings())


def lid():
    l = rbox(OX0, OX1, OY0, OY1, Z_SPLIT, Z_TOP, CORNER_R)
    l = l.cut(rbox(IX0, IX1, IY0, IY1, Z_SPLIT - 1, Z_CEIL, IN_R))
    # screw pillars pressing the PCB down
    for x, y in HOLES:
        l = l.union(cyl(PILLAR_R, Z_CEIL - Z_PCB_TOP - 0.1 + 0.5, (x, y, Z_PCB_TOP + 0.1)))
        l = l.cut(cyl(PILLAR_HOLE / 2, Z_CEIL - Z_PCB_TOP - 1.0, (x, y, Z_PCB_TOP)))
    # where a pillar runs down inside the bottom shell, flatten the side that faces a wall too closely
    keep = rbox(IX0 + PILLAR_WALL_GAP, IX1 - PILLAR_WALL_GAP, IY0 + PILLAR_WALL_GAP, IY1 - PILLAR_WALL_GAP,
                Z_PCB_TOP - 1, Z_SPLIT)
    below = rbox(OX0 - 1, OX1 + 1, OY0 - 1, OY1 + 1, Z_PCB_TOP - 1, Z_SPLIT)
    l = l.cut(below.cut(keep))
    # recessed well around the volume pot so the shaft stands ~9.5 mm proud for a knob
    px, py = POT
    # The well flares out to an oval at the lid surface so fingers reach the side of the knob.
    # Its top is shifted away from the LED (+X side) and the Daisy Seed (+Y side), so it opens left and down.
    l = l.union(flare(POT_WELL_R + POT_WELL_WALL, POT_WELL_FLOOR, Z_TOP,
                      POT_FLARE_RX + POT_WELL_WALL, POT_FLARE_RY + POT_WELL_WALL))
    l = l.cut(flare(POT_WELL_R, POT_WELL_FLOOR + 1.6, Z_TOP + 0.01, POT_FLARE_RX, POT_FLARE_RY))
    l = l.cut(cyl(3.6, 20, (px, py, POT_WELL_FLOOR - 1)))
    # light tube over the status LED
    lx, ly = LED
    l = l.union(cyl(3.7, Z_TOP - (Z_PCB + 13.8), (lx, ly, Z_PCB + 13.8)))
    l = l.cut(cyl(2.7, 30, (lx, ly, Z_PCB)))
    # plunger holes for the preset buttons
    for x, y in BUTTONS:
        l = l.cut(cyl(2.7, 30, (x, y, Z_PCB)))
    # engraved labels
    for txt, x, y, size in [("VOL", px, IY1 - 4.5, 4.0), ("+", 100.0, BUTTONS[0][1], 5.0),
                            ("-", 100.0, BUTTONS[1][1], 5.0), ("PRESET", 104.5, (BUTTONS[0][1] + BUTTONS[1][1]) / 2, 3.0)]:
        t = (cq.Workplane("XY").workplane(offset=Z_TOP - 0.6).center(x, y)
             .text(txt, size, 1.0, combine=False, halign="left" if txt == "PRESET" else "center",
                   valign="center", kind="bold"))
        l = l.cut(t)
    return l.cut(openings())


def plungers():
    parts = None
    for x, y in BUTTONS:
        z0 = Z_PCB + 5.8 + 0.2                       # 0.2 mm above the switch actuator
        p = cyl(2.4, Z_TOP + 1.2 - z0, (x, y, z0))
        p = p.union(cyl(3.8, 0.6, (x, y, Z_CEIL - 2.4)))   # retaining flange under the lid
        p = p.union(cone(3.8, 2.4, 1.4, (x, y, Z_CEIL - 1.8)))
        parts = p if parts is None else parts.union(p)
    return parts


def check_fit(parts, board_step):
    board = cq.importers.importStep(board_step).translate((0, 0, Z_PCB)).val()
    ok = True
    for name, p in parts.items():
        hit = board.intersect(p.val())
        vol = hit.Volume() if hit.isValid() else 0.0
        if vol > 0.01:
            ok = False
            bb = hit.BoundingBox()
            print(f"  COLLISION {name}: {vol:.2f} mm^3 at x[{bb.xmin:.1f},{bb.xmax:.1f}] "
                  f"y[{bb.ymin:.1f},{bb.ymax:.1f}] z[{bb.zmin:.1f},{bb.zmax:.1f}]")
        else:
            print(f"  {name}: no collision with the board or its parts")
    return board, ok


if __name__ == "__main__":
    parts = {"case_bottom": bottom(), "case_lid": lid(), "case_buttons": plungers()}
    for name, p in parts.items():
        cq.exporters.export(p, os.path.join(HERE, name + ".stl"), tolerance=0.02, angularTolerance=0.1)
    print(f"outer size {OX1 - OX0:.1f} x {OY1 - OY0:.1f} x {Z_TOP:.1f} mm, split at z = {Z_SPLIT:.2f}")
    asm = cq.Assembly()
    for name, p in parts.items():
        asm.add(p, name=name, color=cq.Color(0.25, 0.25, 0.28, 1) if name != "case_buttons" else cq.Color(0.8, 0.3, 0.2, 1))
    if len(sys.argv) > 1:
        board, ok = check_fit(parts, sys.argv[1])
        asm.add(board, name="board", color=cq.Color(0.1, 0.5, 0.2, 1))
    asm.save(os.path.join(HERE, "case_assembly.step"))
