"""PCB stage 3 (KiCad's bundled python): add the router's tracks and vias, pour the planes,
tidy the silkscreen, fill zones and save kicad/guitar_amp.kicad_pcb.
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pcbnew
import project_rules

B = os.path.join(HERE, "build")
if os.environ.get("AMP_DESIGN_DIR"):          # another board: its placement.py next to its design.py
    import importlib.util
    KD = os.path.abspath(os.environ["AMP_DESIGN_DIR"])
    _spec = importlib.util.spec_from_file_location("placement", os.path.join(KD, "placement.py"))
    PL = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(PL)
    PROJECT = PL.PROJECT
    GEOM, ROUTES = os.path.join(B, PROJECT + "_geom.json"), os.path.join(B, PROJECT + "_routes.json")
else:
    import placement as PL
    KD = os.path.normpath(os.path.join(HERE, "..", "kicad", "amp_board", "rev_a"))
    PROJECT = "guitar_amp"
    GEOM, ROUTES = os.path.join(B, "geom.json"), os.path.join(B, "routes.json")
PCB = os.path.join(KD, PROJECT + ".kicad_pcb")
mm, MM = pcbnew.FromMM, pcbnew.ToMM
OX, OY = PL.ORIGIN
_GX, _GY = getattr(PL, "GEOM_OFFSET", (0.0, 0.0))     # routes and geometry are board-relative (outline top-left = 0, 0)
OX, OY = OX + _GX, OY + _GY
LAYER = {"F": pcbnew.F_Cu, "B": pcbnew.B_Cu}


def V(x, y):
    return pcbnew.VECTOR2I(mm(x + OX), mm(y + OY))


def main():
    board = pcbnew.LoadBoard(PCB)
    r = json.load(open(ROUTES))
    if r["failed"]:
        print(f"WARNING: {len(r['failed'])} connections were not routed")
    for t in list(board.GetTracks()):
        board.Remove(t)
    if len(board.Zones()):
        # KiCad 10's python API cannot remove zones loaded from a file, so this step only runs on a fresh board
        raise SystemExit("board is already finished: run pcb_place.py first (pipeline: place -> route -> finish)")
    for d in list(board.GetDrawings()):
        if d.GetLayer() != pcbnew.Edge_Cuts:
            board.Remove(d)
    nets = board.GetNetsByName()

    def net(name):
        return nets[name]

    # split tracks at T-junctions so every junction is an end point (KiCad's connectivity likes that best)
    changed = True
    while changed:
        changed = False
        ends = {}
        for t in r["tracks"]:
            for x, y in ((t["x1"], t["y1"]), (t["x2"], t["y2"])):
                ends.setdefault((t["net"], t["layer"]), set()).add((x, y))
        for v in r["vias"]:
            for L in ("F", "B"):
                ends.setdefault((v["net"], L), set()).add((v["x"], v["y"]))
        out = []
        for t in r["tracks"]:
            dx, dy = t["x2"] - t["x1"], t["y2"] - t["y1"]
            L2 = dx * dx + dy * dy
            cut = None
            if L2 > 1e-9:
                for (x, y) in ends[(t["net"], t["layer"])]:
                    u = ((x - t["x1"]) * dx + (y - t["y1"]) * dy) / L2
                    if 1e-6 < u < 1 - 1e-6 and abs(t["x1"] + u * dx - x) + abs(t["y1"] + u * dy - y) < 1e-4:
                        cut = (x, y)
                        break
            if cut:
                out.append(dict(t, x2=cut[0], y2=cut[1])); out.append(dict(t, x1=cut[0], y1=cut[1]))
                changed = True
            else:
                out.append(t)
        r["tracks"] = out
    # a via on a routed (non-plane) net is only useful if tracks meet it on both layers
    def touches(v, layer):
        return any(t["net"] == v["net"] and t["layer"] == layer and
                   (abs(t["x1"] - v["x"]) + abs(t["y1"] - v["y"]) < 1e-3 or abs(t["x2"] - v["x"]) + abs(t["y2"] - v["y"]) < 1e-3)
                   for t in r["tracks"])
    r["vias"] = [v for v in r["vias"] if v["net"] in ("GND", "+3V3") or (touches(v, "F") and touches(v, "B"))]
    # drop zero-use stubs: a track end that meets no pad, via or other track
    g = json.load(open(GEOM))
    def anchored(t, x, y):
        for p in g["pads"]:
            if p["net"] == t["net"] and p["x0"] - 1e-3 <= x <= p["x1"] + 1e-3 and p["y0"] - 1e-3 <= y <= p["y1"] + 1e-3 \
                    and (p["kind"] == "pth" or t["layer"] == "F"):
                return True
        if any(v["net"] == t["net"] and abs(v["x"] - x) + abs(v["y"] - y) < 1e-3 for v in r["vias"]):
            return True
        for o in r["tracks"]:
            if o is t or o["net"] != t["net"] or o["layer"] != t["layer"]:
                continue
            dx, dy = o["x2"] - o["x1"], o["y2"] - o["y1"]
            L2 = dx * dx + dy * dy
            u = 0 if L2 == 0 else max(0, min(1, ((x - o["x1"]) * dx + (y - o["y1"]) * dy) / L2))
            if abs(o["x1"] + u * dx - x) + abs(o["y1"] + u * dy - y) < 1e-3:
                return True
        return False
    while True:
        keep = [t for t in r["tracks"] if anchored(t, t["x1"], t["y1"]) and anchored(t, t["x2"], t["y2"])]
        if len(keep) == len(r["tracks"]):
            break
        r["tracks"] = keep

    seen = set()
    for t in r["tracks"]:
        key = (t["net"], t["layer"]) + tuple(sorted(((t["x1"], t["y1"]), (t["x2"], t["y2"]))))
        if key in seen:
            continue
        seen.add(key)
        s = pcbnew.PCB_TRACK(board)
        s.SetStart(V(t["x1"], t["y1"])); s.SetEnd(V(t["x2"], t["y2"]))
        s.SetWidth(mm(t["w"])); s.SetLayer(LAYER[t["layer"]]); s.SetNet(net(t["net"]))
        board.Add(s)
    for v in r["vias"]:
        via = pcbnew.PCB_VIA(board)
        via.SetPosition(V(v["x"], v["y"]))
        via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        try:
            via.SetWidth(pcbnew.F_Cu, mm(r["via_d"]))
        except TypeError:
            via.SetWidth(mm(r["via_d"]))
        via.SetDrill(mm(r["via_drill"]))
        via.SetNet(net(v["net"]))
        board.Add(via)

    # ---- planes -----------------------------------------------------------------------------
    def zone(netname, layers, name):
        z = pcbnew.ZONE(board)
        ls = pcbnew.LSET()
        for L in layers:
            ls.AddLayer(L)
        z.SetLayerSet(ls)
        z.SetNet(net(netname))
        z.SetZoneName(name)
        o = z.Outline()
        o.NewOutline()
        for x, y in ((-1, -1), (PL.W + 1, -1), (PL.W + 1, PL.H + 1), (-1, PL.H + 1)):
            o.Append(mm(x + OX), mm(y + OY))
        z.SetLocalClearance(mm(0.2))
        z.SetMinThickness(mm(0.2))
        z.SetThermalReliefGap(mm(0.25))
        z.SetThermalReliefSpokeWidth(mm(0.4))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        board.Add(z)
        return z
    zone("GND", [pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.B_Cu], "GND")
    zone("+3V3", [pcbnew.In2_Cu], "+3V3 plane")

    # ---- silkscreen references ------------------------------------------------------------------
    # Try the four sides of each part; if there is no free spot the reference stays on F.Fab only
    # (assembly drawing) rather than landing on top of a neighbour's pads.
    boxes = []                       # occupied rectangles (board-relative mm)
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            b = pad.GetBoundingBox()
            boxes.append((MM(b.GetLeft()) - OX - 0.1, MM(b.GetTop()) - OY - 0.1, MM(b.GetRight()) - OX + 0.1, MM(b.GetBottom()) - OY + 0.1))
    for k in PL.KEEPOUTS:            # cut-outs: no silkscreen there either
        if k[0] == "all":
            boxes.append(tuple(k[1:5]))
    bodies = {}
    for fp in board.GetFootprints():
        cy = fp.GetCourtyard(pcbnew.F_CrtYd)
        b = cy.BBox() if cy.OutlineCount() else fp.GetBoundingBox(False)
        bodies[fp.GetReference()] = (MM(b.GetLeft()) - OX, MM(b.GetTop()) - OY, MM(b.GetRight()) - OX, MM(b.GetBottom()) - OY)

    def free(box, me):
        x0, y0, x1, y1 = box
        if x0 < 0.6 or y0 < 0.6 or x1 > PL.W - 0.6 or y1 > PL.H - 0.6:
            return False
        for (a0, b0, a1, b1) in boxes:
            if x0 < a1 and x1 > a0 and y0 < b1 and y1 > b0:
                return False
        for ref, (a0, b0, a1, b1) in bodies.items():
            if ref != me and ref != "A1" and x0 < a1 and x1 > a0 and y0 < b1 and y1 > b0:
                return False
        return True

    hidden = []
    order = sorted(board.GetFootprints(), key=lambda f: -f.GetArea())
    for fp in order:
        ref = fp.GetReference()
        txt = fp.Reference()
        txt.SetLayer(pcbnew.F_SilkS)
        txt.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8)))
        txt.SetTextThickness(mm(0.12))
        txt.SetVisible(True)
        if ref.startswith("H"):
            txt.SetVisible(False)
            continue
        x0, y0, x1, y1 = bodies[ref]
        x0, x1 = max(x0, 0), min(x1, PL.W); y0, y1 = max(y0, 0), min(y1, PL.H)
        w, h = len(ref) * 0.72 + 0.2, 1.0
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        cands = [(cx, y0 - h / 2 - 0.05, 0), (cx, y1 + h / 2 + 0.05, 0), (x0 - w / 2 - 0.05, cy, 0), (x1 + w / 2 + 0.05, cy, 0),
                 (x0 - h / 2 - 0.05, cy, 90), (x1 + h / 2 + 0.05, cy, 90),
                 (x0 + w / 2, y0 - h / 2 - 0.05, 0), (x1 - w / 2, y0 - h / 2 - 0.05, 0), (x0 + w / 2, y1 + h / 2 + 0.05, 0), (x1 - w / 2, y1 + h / 2 + 0.05, 0)]
        if (x1 - x0) > 9 and (y1 - y0) > 5:           # big parts: the reference can sit inside the outline
            cands = [(cx, cy, 0), (cx, cy - 2, 0), (cx, cy + 2, 0)] + cands
        done = False
        for (tx, ty, rot) in cands:
            bw, bh = (w, h) if rot == 0 else (h, w)
            box = (tx - bw / 2, ty - bh / 2, tx + bw / 2, ty + bh / 2)
            if free(box, ref if not ((x1 - x0) > 9 and (y1 - y0) > 5) else ref):
                txt.SetPosition(V(tx, ty))
                txt.SetTextAngleDegrees(rot)
                txt.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
                txt.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)
                boxes.append(box)
                done = True
                break
        if not done:
            txt.SetLayer(pcbnew.F_Fab)
            txt.SetPosition(V(cx, cy))
            txt.SetTextAngleDegrees(0)
            txt.SetTextSize(pcbnew.VECTOR2I(mm(0.5), mm(0.5)))
            txt.SetTextThickness(mm(0.08))
            hidden.append(ref)
        # the footprint's own ${REFERENCE} copy on F.Fab would double up with a moved reference
        for g in fp.GraphicalItems():
            if isinstance(g, pcbnew.PCB_TEXT) and g.GetLayer() == pcbnew.F_Fab and not done:
                g.SetVisible(False)

    def label(text, x, y, size=1.0, layer=pcbnew.F_SilkS, rot=0):
        t = pcbnew.PCB_TEXT(board)
        t.SetText(text); t.SetLayer(layer); t.SetPosition(V(x, y))
        t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size))); t.SetTextThickness(mm(size * 0.15))
        t.SetTextAngleDegrees(rot)
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER); t.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)
        if layer == pcbnew.B_SilkS:
            t.SetMirrored(True)
        board.Add(t)
    for text, x, y, size, rot in getattr(PL, "LABELS", []):
        label(text, x, y, size, rot=rot)
    for text, x, y, size, rot in getattr(PL, "LABELS_BACK", []):
        label(text, x, y, size, pcbnew.B_SilkS, rot)

    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(PCB, board)
    project_rules.apply(os.path.join(KD, PROJECT + ".kicad_pro"))
    print(f"{len(seen)} track segments, {len(r['vias'])} vias, 2 planes; {len(hidden)} references on F.Fab only: {' '.join(sorted(hidden))}")


if __name__ == "__main__":
    main()
