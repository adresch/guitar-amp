"""Builds the Proto 1 case in BetterCad through its MCP server. Writes the call list as JSON on stdout.

Run:  python3 build_case.py > calls.json && python3 bettercad_client.py calls.json q
then save_model / export_model through the same client (see the BetterCad MCP README).

Screws: 4 x M3 x 12 from underneath into M3 x 5.7 heat-set inserts in the lid pillars.

Fixes over gen_case.py: the floor posts broke off because the 3 mm counterbore went through the 2 mm floor and
left a 0.4 mm ring holding each post. Posts now sit on a 10 mm boss, the counterbore stays inside it, and each post
and lid pillar is ribbed into the two nearest walls. The outline follows the board edges (plus a pod for the ESP32
antenna), and the guitar jack's housing butts against a 3 mm wall with its nut tightened on the outside."""
import json, sys

# ---------------- board-derived geometry (world: X = KiCad X, Y = -KiCad Y, Z up) ----------------
PCB_T = 1.51
HOLES = [(63.5, -53.5), (144.5, -53.5), (63.5, -106.5), (144.5, -106.5)]
FLOOR, STANDOFF = 2.0, 4.0
Z_PCB = FLOOR + STANDOFF                   # PCB underside
Z_PCB_TOP = Z_PCB + PCB_T
Z_CEIL, LID_T = 26.5, 2.0
Z_TOP = Z_CEIL + LID_T
JACK_Y, JACK_Z = -79.61, Z_PCB + 9.52      # J2 axis
Z_SPLIT = JACK_Z
JACK_FRONT = 60.0                          # J2 housing front face (= board edge); its 3/8" thread comes out here
# Hole through the 3 mm wall for the jack's 10.9 mm front, with no nut covering it, so it is sized snug: 11.6 mm.
# On Proto 1 the jack sits about 1 mm above the axis the model gives (JACK_Z): with an 11 mm hole the lid came down
# on it ~1 mm early, and in the 13 mm centred hole it sat visibly high. So the hole is centred 1 mm higher. The
# split stays at JACK_Z; the bottom's opening is 11.4 mm wide there, still wider than the jack.
JACK_WALL, JACK_HOLE = 3.0, 11.6
JACK_HOLE_Z = JACK_Z + 1.0
PHONES_X, PHONES_Z, PHONES_D = 132.0, Z_PCB + 4.09, 6.0   # J3 nose, front at Y = -47.7
USBC_Y, USBC_Z = -96.45, Z_PCB + 3.22
DAISY_USB_Y, DAISY_USB_Z = -80.9, 22.1
POT, LED = (71.8, -96.9), (85.25, -96.75)
BUTTONS = [(94.05, -95.45), (94.05, -103.75)]

WALL = 2.0
# inner cavity: board edges (60..148, -110..-50) + 0.4 mm (0.1 on the jack side), and a pod round the ESP32 antenna.
# The USB-C side gets 0.7 mm: J1's shell sticks out 0.57 mm past the board edge, and the strip of wall above its
# slot (slot top 14.0, split 15.5) caught it as the board went in at 0.4.
IX0, IX1, IY0, IY1 = JACK_FRONT - 0.1, 148.7, -110.4, -49.6
ANT_X0, ANT_X1, ANT_Y = 99.4, 118.6, -116.9                          # ESP32 module x 100..118, to y -116.44
inner = [(IX0, IY0), (ANT_X0, IY0), (ANT_X0, ANT_Y), (ANT_X1, ANT_Y), (ANT_X1, IY0), (IX1, IY0), (IX1, IY1),
         (IX0, IY1)]
W = WALL
WL = JACK_WALL
outer = [(IX0 - WL, IY0 - W), (ANT_X0 - W, IY0 - W), (ANT_X0 - W, ANT_Y - W), (ANT_X1 + W, ANT_Y - W),
         (ANT_X1 + W, IY0 - W), (IX1 + W, IY0 - W), (IX1 + W, IY1 + W), (IX0 - WL, IY1 + W)]

calls = []
def c(tool, **a): calls.append([tool, a])

c("new_model", name="Guitar amp case (Proto 1)")
# ---- shell ----
c("add_sketch", plane="XY", offset=0, name="Outer outline", shapes=[{"type": "outline", "points": outer}])
c("extrude", sketch="sketch1", distance=Z_TOP, body_id="shell", body_name="Case", name="Case block")
c("fillet_edges", body="shell", edges=["vertical"], radius=2.0)
c("fillet_edges", body="shell", edges=["top"], radius=1.2)
c("add_sketch", plane="XY", offset=FLOOR, name="Cavity outline", shapes=[{"type": "outline", "points": inner}])
c("extrude", sketch="sketch2", distance=Z_CEIL - FLOOR, operation="cut", targets=["shell"], name="Hollow out")

# ---- openings through the walls ----
# J2: hole for the threaded bushing; the nut goes on outside. The split runs through its axis.
c("add_shape", kind="cylinder", size={"x": JACK_HOLE, "z": 6}, position={"x": IX0 - WL - 2, "y": JACK_Y, "z": JACK_HOLE_Z},
  rotation={"y": 90}, id="jackHole", hole=True, name="Guitar jack hole")
# J3: nose hole, opened up to the split so the nose drops in; the lid fills the slot back down
c("add_shape", kind="cylinder", size={"x": PHONES_D + 0.6, "z": 6}, position={"x": PHONES_X, "y": IY1 - 1, "z": PHONES_Z},
  rotation={"x": -90}, id="phonesHole", hole=True, name="Phones jack hole")
c("add_shape", kind="box", size={"x": PHONES_D + 0.6, "y": 6, "z": Z_SPLIT - PHONES_Z},
  position={"x": PHONES_X, "y": IY1 + 2, "z": PHONES_Z}, id="phonesSlot", hole=True, name="Phones jack slot")
c("combine_bodies", target="shell", tools=[{"body": "jackHole", "op": "cut"}, {"body": "phonesHole", "op": "cut"},
                                           {"body": "phonesSlot", "op": "cut"}], name="Jack openings")
# J1 and the Daisy's USB-C: rounded rectangles through the right wall, sized for a cable plug with its moulded grip
import math
def rrect(cu, cv, w, h, r, n=6):
    pts = []
    for (du, dv, a0) in [(w / 2 - r, h / 2 - r, 0), (-(w / 2 - r), h / 2 - r, 90), (-(w / 2 - r), -(h / 2 - r), 180), (w / 2 - r, -(h / 2 - r), 270)]:
        for k in range(n + 1):
            a = math.radians(a0 + 90 * k / n)
            pts.append([round(cu + du + r * math.cos(a), 3), round(cv + dv + r * math.sin(a), 3)])
    return {"type": "outline", "points": pts}
USBC_W, USBC_H = 13.5, 9.5                 # power USB-C (was 12.6 x 7.0: too low for a plug's grip)
DAISY_USB_W, DAISY_USB_H = 13.0, 9.2       # was 7.6: on the print the connector sat ~0.4 mm low, ~2 mm off the bottom edge
# Proto 1 (v2 print): the connector sat ~1.25 mm off centre towards the "USB" label (gaps 3.6 / 1.1 mm) and ~0.5 mm
# high (2.5 mm above, 3.5 below), measured from a photo. The slot follows it: centred on the connector again.
DAISY_SLOT_Y = DAISY_USB_Y + 1.25
DAISY_SLOT_Z = DAISY_USB_Z
c("add_sketch", plane="YZ", offset=IX1 - 1, name="USB slots", shapes=[
    rrect(USBC_Y, USBC_Z, USBC_W, USBC_H, 2.5), rrect(DAISY_SLOT_Y, DAISY_SLOT_Z, DAISY_USB_W, DAISY_USB_H, 2.5)])
c("extrude", sketch="sketch3", distance=W + 2, operation="cut", targets=["shell"], name="USB-C slots")

# ---- split into bottom and lid at the guitar jack's axis ----
c("split_body", body="shell", plane="XY", offset=Z_SPLIT, keep="both", new_body_id="lid")

# ---- bottom: posts tied into the walls, screw holes with a shallow counterbore inside a 10 mm boss ----
tools = []
for i, (hx, hy) in enumerate(HOLES, 1):
    c("add_shape", kind="cylinder", size={"x": 10, "z": 3.3}, position={"x": hx, "y": hy, "z": 0}, id=f"boss{i}", name=f"Post {i} base")
    c("add_shape", kind="cylinder", size={"x": 7.6, "z": Z_PCB}, position={"x": hx, "y": hy, "z": 0}, id=f"post{i}", name=f"Post {i}")
    wx = IX0 - 1 if hx < 100 else IX1 + 1          # nearest side wall
    wy = IY1 + 1 if hy > -80 else IY0 - 1          # nearest end wall
    c("add_shape", kind="box", size={"x": abs(wx - hx), "y": 3, "z": Z_PCB}, position={"x": (wx + hx) / 2, "y": hy, "z": 0}, id=f"ribx{i}", name=f"Post {i} rib to side wall")
    c("add_shape", kind="box", size={"x": 3, "y": abs(wy - hy), "z": Z_PCB}, position={"x": hx, "y": (wy + hy) / 2, "z": 0}, id=f"riby{i}", name=f"Post {i} rib to end wall")
    tools += [{"body": f"boss{i}", "op": "join"}, {"body": f"post{i}", "op": "join"},
              {"body": f"ribx{i}", "op": "join"}, {"body": f"riby{i}", "op": "join"}]
# support posts under the board's middle, where it gets pushed: under each PRESET switch (between its four legs,
# 0.87 mm clear of the solder pads) and under the volume pot (0.6 mm clear of its mounting tabs)
for i, (sx, sy, d) in enumerate([(BUTTONS[0][0], BUTTONS[0][1], 4.0), (BUTTONS[1][0], BUTTONS[1][1], 4.0), (POT[0], POT[1], 3.6)], 1):
    c("add_shape", kind="cylinder", size={"x": d, "z": Z_PCB - 1}, position={"x": sx, "y": sy, "z": 1}, id=f"support{i}", name=f"Board support {i}")
    tools.append({"body": f"support{i}", "op": "join"})
c("combine_bodies", target="shell", tools=tools, name="Posts")
tools = []
for i, (hx, hy) in enumerate(HOLES, 1):
    c("add_shape", kind="cylinder", size={"x": 3.4, "z": Z_PCB + 2}, position={"x": hx, "y": hy, "z": -1}, id=f"bore{i}", hole=True, name=f"M3 clearance {i}")
    c("add_shape", kind="cylinder", size={"x": 6.2, "z": 4.0}, position={"x": hx, "y": hy, "z": -1}, id=f"cbore{i}", hole=True, name=f"Counterbore {i}")
    tools += [{"body": f"bore{i}", "op": "cut"}, {"body": f"cbore{i}", "op": "cut"}]
# rubber-foot dimples
for i, (fx, fy) in enumerate([(73, -102), (135, -102), (73, -58), (135, -58)], 1):
    c("add_shape", kind="cylinder", size={"x": 8.4, "z": 0.7}, position={"x": fx, "y": fy, "z": -0.1}, id=f"foot{i}", hole=True, name=f"Foot {i}")
    tools.append({"body": f"foot{i}", "op": "cut"})
c("combine_bodies", target="shell", tools=tools, name="Screw holes and feet")

# alignment tabs: hang 2.5 mm down from the lid's walls, 0.15 mm inside the bottom's walls, so the halves can't
# shift. They used to rise from the bottom, on a wall thickened inward below the split: that stood 1.35 mm over the
# board's edge (only 0.1-0.4 mm away from the walls), so the board couldn't be lowered into the bottom. Now the
# bottom's walls are straight inside, and the lid carries the tabs and their roots (the same volume, mirrored about
# the split, so they still miss the lid's pillars, ribs, knob well and slot filler, and the guitar jack).
# The lid prints top-face-down, so the tabs print straight up from its walls.
TAB_T, TAB_H, TAB_GAP = 1.2, 2.5, 0.15
TABS = [("y", IY1 - TAB_GAP - TAB_T / 2, 72, 92), ("y", IY1 - TAB_GAP - TAB_T / 2, 100, 120),      # top wall
        ("y", IY0 + TAB_GAP + TAB_T / 2, 86, 97), ("y", IY0 + TAB_GAP + TAB_T / 2, 122, 140),      # bottom wall
        ("x", IX1 - TAB_GAP - TAB_T / 2, -70, -58), ("x", IX1 - TAB_GAP - TAB_T / 2, -103, -91),   # right wall
        ("x", IX0 + TAB_GAP + TAB_T / 2, -67, -58)]                                                 # left wall
tools = []
for i, (axis, at, a0, a1) in enumerate(TABS, 1):
    size = {"x": a1 - a0, "y": TAB_T, "z": TAB_H + 0.5} if axis == "y" else {"x": TAB_T, "y": a1 - a0, "z": TAB_H + 0.5}
    pos = {"x": (a0 + a1) / 2, "y": at, "z": Z_SPLIT - TAB_H} if axis == "y" else {"x": at, "y": (a0 + a1) / 2, "z": Z_SPLIT - TAB_H}
    c("add_shape", kind="box", size=size, position=pos, id=f"tab{i}", name=f"Alignment tab {i}")
    # above the split the lid's wall is thickened inward to carry the tab (its ledge faces up as the lid prints)
    root = TAB_GAP + TAB_T + 0.5           # from 0.5 mm inside the wall to the tab's inner face
    inward = 1 if (axis == "x" and at < 100) or (axis == "y" and at < -80) else -1   # direction into the cavity
    wall_face = (IX0 if at < 100 else IX1) if axis == "x" else (IY0 if at < -80 else IY1)
    mid = wall_face + inward * (root / 2 - 0.5)
    rsize = {"x": a1 - a0, "y": root, "z": 3.0} if axis == "y" else {"x": root, "y": a1 - a0, "z": 3.0}
    rpos = {"x": (a0 + a1) / 2, "y": mid, "z": Z_SPLIT} if axis == "y" else {"x": mid, "y": (a0 + a1) / 2, "z": Z_SPLIT}
    c("add_shape", kind="box", size=rsize, position=rpos, id=f"tabRoot{i}", name=f"Alignment tab {i} root")
    tools += [{"body": f"tab{i}", "op": "join"}, {"body": f"tabRoot{i}", "op": "join"}]
c("combine_bodies", target="lid", tools=tools, name="Alignment tabs")
PILLAR_D = 7.4                             # lid pillar: takes an M3 heat-set insert (4.0 mm hole) with 1.7 mm round it
tools = []
for i, (hx, hy) in enumerate(HOLES, 1):    # relief in the bottom's walls so the pillars clear them by 0.7 mm
    c("add_shape", kind="cylinder", size={"x": PILLAR_D + 1.4, "z": Z_SPLIT + 1 - Z_PCB_TOP}, position={"x": hx, "y": hy, "z": Z_PCB_TOP}, id=f"relief{i}", hole=True, name=f"Pillar relief {i}")
    tools.append({"body": f"relief{i}", "op": "cut"})
c("combine_bodies", target="shell", tools=tools, name="Pillar reliefs")

# ---- lid: screw pillars with ribs to the walls ----
tools = []
for i, (hx, hy) in enumerate(HOLES, 1):
    c("add_shape", kind="cylinder", size={"x": PILLAR_D, "z": Z_CEIL + 0.5 - (Z_PCB_TOP + 0.05)},
      position={"x": hx, "y": hy, "z": Z_PCB_TOP + 0.05}, id=f"pillar{i}", name=f"Lid pillar {i}")
    wx = IX0 - 1 if hx < 100 else IX1 + 1
    wy = IY1 + 1 if hy > -80 else IY0 - 1
    c("add_shape", kind="box", size={"x": abs(wx - hx), "y": 2.4, "z": Z_CEIL + 0.5 - Z_SPLIT}, position={"x": (wx + hx) / 2, "y": hy, "z": Z_SPLIT}, id=f"lribx{i}", name=f"Pillar {i} rib to side wall")
    c("add_shape", kind="box", size={"x": 2.4, "y": abs(wy - hy), "z": Z_CEIL + 0.5 - Z_SPLIT}, position={"x": hx, "y": (wy + hy) / 2, "z": Z_SPLIT}, id=f"lriby{i}", name=f"Pillar {i} rib to end wall")
    tools += [{"body": f"pillar{i}", "op": "join"}, {"body": f"lribx{i}", "op": "join"}, {"body": f"lriby{i}", "op": "join"}]
# tongue that fills the phones-jack slot above the nose
c("add_shape", kind="box", size={"x": PHONES_D + 0.2, "y": W + 0.4, "z": Z_SPLIT - (PHONES_Z + PHONES_D / 2 + 0.3)},
  position={"x": PHONES_X, "y": IY1 + W / 2 - 0.2, "z": PHONES_Z + PHONES_D / 2 + 0.3}, id="tongue", name="Phones slot filler")
tools.append({"body": "tongue", "op": "join"})
c("combine_bodies", target="lid", tools=tools, name="Pillars, slot filler")

# volume knob well: one straight-walled well round both the knob and the status LED (no wall between them, no
# overhangs to print). Its outline is the hull of four circles, pushed as far as what's under the lid allows:
# the guitar jack's housing above the knob (top 23 mm), the corner screw's pilot hole down-left (2.5 mm clear),
# the case walls, and the + button's hole and plunger flange next to the LED. The LED's dome pokes 1.6 mm
# through the floor. A knob up to 14 mm across fits.
import math
def hull(circles, grow=0.0, n=96):
    pts = []
    for k in range(n):
        a = 2 * math.pi * k / n; ux, uy = math.cos(a), math.sin(a)
        cx, cy, r = max(circles, key=lambda t: t[0] * ux + t[1] * uy + t[2])
        pts.append([round(cx + (r + grow) * ux, 3), round(cy + (r + grow) * uy, 3)])
    return {"type": "outline", "points": pts}
FLOOR_Z = Z_PCB + 10.0                     # underside of the well floor; its top is 1.6 mm higher
WELL = [(POT[0], POT[1] - 1.3, 9.2),       # round the knob, 1.3 mm below the shaft (jack above)
        (67.3, -96.5, 6.3),                # out to the left wall (its wall merges into the case wall)
        (74.0, -103.0, 6.5),               # down to the bottom wall
        (LED[0], LED[1], 4.0)]             # the LED
c("add_sketch", plane="XY", offset=FLOOR_Z, name="Knob well wall", shapes=[hull(WELL, 1.2)])
c("extrude", sketch="sketch4", distance=Z_TOP - 0.3 - FLOOR_Z, operation="join", targets=["lid"], name="Knob well wall")
c("add_sketch", plane="XY", offset=FLOOR_Z + 1.6, name="Knob well", shapes=[hull(WELL)])
c("extrude", sketch="sketch5", distance=Z_TOP + 1 - (FLOOR_Z + 1.6), operation="cut", targets=["lid"], name="Knob well")
KNOB_TOP = (POT[0], POT[1])

# button guide tubes: on Proto 1 the plungers, guided only by the 2 mm lid, tipped and jammed. Each now slides in a
# tube hanging 7.5 mm under the lid: 9.5 mm of guide at 0.2 mm a side, so it can tip ~2 degrees at most. The lid
# prints top-face-down, so the tubes print straight up from it.
PLUNGER_D, BTN_BORE, TUBE_WALL, TUBE_BOTTOM = 4.8, 5.2, 1.2, Z_CEIL - 7.5
tools = []
for i, (bx, by) in enumerate(BUTTONS, 1):
    c("add_shape", kind="cylinder", size={"x": BTN_BORE + 2 * TUBE_WALL, "z": Z_CEIL + 0.5 - TUBE_BOTTOM}, position={"x": bx, "y": by, "z": TUBE_BOTTOM},
      id=f"btnTube{i}", name=f"Button guide tube {i}")
    tools.append({"body": f"btnTube{i}", "op": "join"})
c("combine_bodies", target="lid", tools=tools, name="Button guide tubes")

tools = []
c("add_shape", kind="cylinder", size={"x": 7.2, "z": 8}, position={"x": POT[0], "y": POT[1], "z": Z_PCB + 9}, id="potHole", hole=True, name="Pot shaft hole")
c("add_shape", kind="cylinder", size={"x": 5.4, "z": 30}, position={"x": LED[0], "y": LED[1], "z": Z_PCB}, id="ledHole", hole=True, name="LED hole")
tools += [{"body": "potHole", "op": "cut"}, {"body": "ledHole", "op": "cut"}]
for i, (bx, by) in enumerate(BUTTONS, 1):
    c("add_shape", kind="cylinder", size={"x": BTN_BORE, "z": 30}, position={"x": bx, "y": by, "z": Z_PCB}, id=f"btnHole{i}", hole=True, name=f"Button hole {i}")
    tools.append({"body": f"btnHole{i}", "op": "cut"})
for i, (hx, hy) in enumerate(HOLES, 1):
    # M3 heat-set insert (M3 x 5.7, pressed in from below), then room for the end of an M3 x 12 screw
    c("add_shape", kind="cylinder", size={"x": 4.0, "z": 6.0 + 0.5}, position={"x": hx, "y": hy, "z": Z_PCB_TOP - 0.5}, id=f"insert{i}", hole=True, name=f"Insert hole {i}")
    c("add_shape", kind="cylinder", size={"x": 3.2, "z": 16.0 - Z_PCB_TOP}, position={"x": hx, "y": hy, "z": Z_PCB_TOP}, id=f"screwEnd{i}", hole=True, name=f"Screw end room {i}")
    tools += [{"body": f"insert{i}", "op": "cut"}, {"body": f"screwEnd{i}", "op": "cut"}]
c("combine_bodies", target="lid", tools=tools, name="Lid holes")

# labels
for txt, x, y, h in [("VOL", KNOB_TOP[0], -85.0, 3.5), ("+", 100.0, BUTTONS[0][1], 4.5), ("-", 100.0, BUTTONS[1][1], 4.5),
                     ("PRESET", 113.0, (BUTTONS[0][1] + BUTTONS[1][1]) / 2, 3.0)]:
    c("engrave_text", body="lid", face="top", text=txt, height=h, depth=0.6, at=[x, y, Z_TOP])
# side labels next to the openings (vertical walls: no overhang)
OX0, OX1, OY1 = IX0 - JACK_WALL, IX1 + W, IY1 + W
for body, face, txt, at in [("lid", "-x", "IN", [OX0, -62.0, 22.0]), ("lid", "+y", "PHONES", [PHONES_X, OY1, 21.5]),
                            ("lid", "+x", "USB", [OX1, -66.0, DAISY_SLOT_Z]), ("shell", "+x", "PWR", [OX1, -83.0, USBC_Z])]:
    c("engrave_text", body=body, face=face, text=txt, height=3.5, depth=0.5, at=at)

# ---- button plungers ----
# A 4.8 mm rod from the switch to 1.2 mm above the lid, with a 7 mm flange 0.4 mm under its guide tube so it can't
# fall out of the top: drop each one into its tube from inside before closing the case. A 45-degree cone under the
# flange lets it print upright without supports.
for i, (bx, by) in enumerate(BUTTONS, 1):
    z0 = Z_PCB + 5.8 + 0.2
    fz = TUBE_BOTTOM - 0.4 - 0.8           # flange bottom
    c("add_shape", kind="cylinder", size={"x": PLUNGER_D, "z": Z_TOP + 1.2 - z0}, position={"x": bx, "y": by, "z": z0}, id=f"plunger{i}", name=f"Plunger {i}", colour="#e0702a")
    c("add_shape", kind="cylinder", size={"x": 7.0, "z": 0.8}, position={"x": bx, "y": by, "z": fz}, id=f"flange{i}", name=f"Plunger {i} flange")
    c("add_shape", kind="cone", size={"x": 7.0, "z": 3.5}, position={"x": bx, "y": by, "z": fz}, rotation={"x": 180}, id=f"cone{i}", name=f"Plunger {i} flange support")
    c("combine_bodies", target=f"plunger{i}", tools=[{"body": f"flange{i}", "op": "join"}, {"body": f"cone{i}", "op": "join"}], name=f"Plunger {i}")
    c("chamfer_edges", body=f"plunger{i}", edges=["top"], distance=0.5)

# ---- volume pot extension: a plain 10 mm cylinder pushed onto the pot's 6 mm D-shaft, up to 8 mm above the lid ----
# The same 10 mm all along (no step), so it is the knob itself, or takes a knob with a 10 mm bore. The pot shaft ends
# about 10 mm above the well floor (27.6 in the pot model, which is approximate; no flat in it): the bore grips all
# of it, round (6.0) for the lower 3 mm and D for the top 7 mm (Alps D-flats can be that short), made slightly tight
# so it holds by friction; the flat stops it slipping.
# Print it upright (bore down): the bore's roof is a 6 mm bridge. PLA holes come out ~0.1 mm small: if it won't go
# on, open EXT_BORE / EXT_BORE_FLAT by 0.05-0.1 mm; if it slips, close them.
EXT_BORE, EXT_BORE_FLAT = 5.95, 4.45       # pot shaft: 6.0 mm, 4.5 mm across the flat
EXT_OD, EXT_FLAT_LEN = 10.0, 7.0
SHAFT_TOP = 27.6
EXT_Z0 = FLOOR_Z + 1.6 + 0.3               # 0.3 mm off the well floor so it doesn't rub
EXT_BORE_TOP = SHAFT_TOP + 0.4             # room in case the real shaft is a bit longer
EXT_TOP = Z_TOP + 8.0
def d_shape(d, flat, n=72):
    """A D outline round the pot axis, flat on the +y side at flat - d/2 from the axis."""
    r, yf = d / 2, flat - d / 2
    a0 = math.asin(yf / r)                 # the circle meets the flat at angles a0 and pi - a0
    pts = [[round(POT[0] + r * math.cos(a), 3), round(POT[1] + r * math.sin(a), 3)]
           for a in [math.pi - a0 + (2 * math.pi - (math.pi - 2 * a0)) * k / n for k in range(n + 1)]]
    return {"type": "outline", "points": pts}
c("add_shape", kind="cylinder", size={"x": EXT_OD, "z": EXT_TOP - EXT_Z0}, position={"x": POT[0], "y": POT[1], "z": EXT_Z0},
  id="potExt", name="Pot extension", colour="#e0702a")
c("add_shape", kind="cylinder", size={"x": 6.0, "z": EXT_BORE_TOP - EXT_FLAT_LEN - EXT_Z0 + 0.02},
  position={"x": POT[0], "y": POT[1], "z": EXT_Z0 - 0.01}, id="extRound", name="Pot extension bore, round part")
c("combine_bodies", target="potExt", tools=[{"body": "extRound", "op": "cut"}], name="Pot extension bore, round part")
c("add_sketch", plane="XY", offset=EXT_BORE_TOP - EXT_FLAT_LEN, name="Pot extension bore", shapes=[d_shape(EXT_BORE, EXT_BORE_FLAT)])
c("extrude", sketch="sketch14", distance=EXT_FLAT_LEN, operation="cut", targets=["potExt"], name="Pot extension bore")
c("chamfer_edges", body="potExt", edges=["top"], distance=0.6)

json.dump(calls, sys.stdout)
