"""PCB stage 1 (run with KiCad's bundled python): create the board, place every footprint from
placement.py, assign nets from the netlist, draw the outline, and dump geometry for the router.

  KiCad-python tools/pcb_place.py        -> kicad/amp_board/rev_a/guitar_amp.kicad_pcb (unrouted) + tools/build/geom.json
  AMP_DESIGN_DIR=kicad/brain/rev_a KiCad-python tools/pcb_place.py
                                         -> another board: its placement.py + <PROJECT>.net, next to its design.py
"""
import importlib.util, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pcbnew
from sexp import parse, find, find1
from kicad_paths import KFP

BUILD = os.path.join(HERE, "build")
if os.environ.get("AMP_DESIGN_DIR"):
    KD = os.path.abspath(os.environ["AMP_DESIGN_DIR"])
    _spec = importlib.util.spec_from_file_location("placement", os.path.join(KD, "placement.py"))
    PL = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(PL)
    PROJECT = PL.PROJECT
    GEOM = os.path.join(BUILD, PROJECT + "_geom.json")
else:
    import placement as PL
    KD = os.path.normpath(os.path.join(HERE, "..", "kicad", "amp_board", "rev_a"))
    PROJECT = "guitar_amp"
    GEOM = os.path.join(BUILD, "geom.json")
PCB = os.path.join(KD, PROJECT + ".kicad_pcb")
mm, MM = pcbnew.FromMM, pcbnew.ToMM
OX, OY = PL.ORIGIN


def V(x, y):
    return pcbnew.VECTOR2I(mm(x + OX), mm(y + OY))


def load_netlist():
    nl = parse(open(os.path.join(KD, PROJECT + ".net"), encoding="utf-8").read())[0]
    comps = {}
    for c in find(find1(nl, "components"), "comp"):
        ref = find1(c, "ref")[1]
        sp = find1(c, "sheetpath")
        props = {p[1][1]: (p[2][1] if len(p) > 2 and len(p[2]) > 1 else "") for p in find(c, "property")}
        comps[ref] = dict(value=find1(c, "value")[1], fp=find1(c, "footprint")[1],
                          path=find1(sp, "tstamps")[1] + find1(c, "tstamps")[1],
                          sheetname=find1(sp, "names")[1], props=props,
                          fields={f[1][1]: (f[2] if len(f) > 2 else "") for f in find(find1(c, "fields") or [], "field")})
    nets, pins = [], {}
    for net in find(find1(nl, "nets"), "net"):
        name = find1(net, "name")[1]
        nets.append(name)
        for node in find(net, "node"):
            pins[(find1(node, "ref")[1], find1(node, "pin")[1])] = name
    return comps, nets, pins


def main():
    comps, nets, pins = load_netlist()
    missing = set(comps) - set(PL.PLACE)
    extra = set(PL.PLACE) - set(comps)
    if missing or extra:
        raise SystemExit(f"placement.py mismatch: missing {sorted(missing)} extra {sorted(extra)}")

    board = pcbnew.BOARD()
    board.SetCopperLayerCount(getattr(PL, "LAYERS", 4))
    netinfo = {}
    for n in nets:
        ni = pcbnew.NETINFO_ITEM(board, n)
        board.Add(ni)
        netinfo[n] = ni

    GX, GY = getattr(PL, "GEOM_OFFSET", (0.0, 0.0))     # router works in board-relative mm (outline top-left = 0, 0)
    GOX, GOY = OX + GX, OY + GY
    geom = dict(W=PL.W, H=PL.H, origin=[GOX, GOY], outline=[[x - GX, y - GY] for x, y in PL.outline()], pads=[], courtyards=[],
                holes=[[x - GX, y - GY] for x, y in PL.HOLES], keepouts=PL.KEEPOUTS)

    def add_fp(ref, libname, x, y, rot, value="", path=None, board_only=False):
        lib, name = libname.split(":")
        base = KD + "/" if os.path.isdir(os.path.join(KD, lib + ".pretty")) else KFP
        fp = pcbnew.FootprintLoad(base + lib + ".pretty", name)
        if fp is None:
            raise SystemExit(f"cannot load {libname}")
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetReference(ref)
        fp.SetValue(value)
        board.Add(fp)
        fp.SetPosition(V(x, y))
        fp.SetOrientationDegrees(rot)
        if path:
            fp.SetPath(pcbnew.KIID_PATH(path))
        if board_only:
            fp.SetAttributes(fp.GetAttributes() | pcbnew.FP_BOARD_ONLY | pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES)
        # footprints that carry their own Edge.Cuts notch: the outline is drawn by us instead
        for g in list(fp.GraphicalItems()):
            if g.GetLayer() == pcbnew.Edge_Cuts:
                fp.Remove(g)
        return fp

    for ref, (x, y, rot) in PL.PLACE.items():
        c = comps[ref]
        fp = add_fp(ref, c["fp"], x, y, rot, c["value"], c["path"])
        if "dnp" in c["props"]:
            fp.SetDNP(True)
        fp.SetAttributes(fp.GetAttributes() & ~pcbnew.FP_EXCLUDE_FROM_BOM)      # every schematic part is in the BOM
        for name, val in c["fields"].items():                                   # keep symbol fields on the footprint
            if name in ("Footprint", "Reference", "Value"):
                continue
            if fp.HasField(name):
                fp.GetField(name).SetText(str(val))
            else:
                fp.SetField(name, str(val))
            fp.GetField(name).SetVisible(False)
        try:
            fp.SetSheetname("/" + c["sheetname"].strip("/") + "/")
        except Exception:
            pass
        for pad in fp.Pads():
            n = pins.get((ref, pad.GetNumber()))
            if n:
                pad.SetNet(netinfo[n])
    for i, (x, y) in enumerate(PL.HOLES, 1):
        add_fp(f"H{i}", "MountingHole:MountingHole_3.2mm_M3", x, y, 0, "M3", board_only=True)

    # reference text: small, so the dense areas stay readable
    for fp in board.GetFootprints():
        r = fp.Reference()
        r.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8)))
        r.SetTextThickness(mm(0.12))
        fp.Value().SetVisible(False)

    # outline
    pts = PL.outline()
    for a, b in zip(pts, pts[1:] + pts[:1]):
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetLayer(pcbnew.Edge_Cuts)
        s.SetStart(V(*a)); s.SetEnd(V(*b)); s.SetWidth(mm(0.1))
        board.Add(s)

    # geometry dump (board-relative mm)
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        c = fp.GetPosition()
        cy = fp.GetCourtyard(pcbnew.F_CrtYd)
        polys = []
        for i in range(cy.OutlineCount()):
            o = cy.Outline(i)
            polys.append([[MM(o.CPoint(j).x) - GOX, MM(o.CPoint(j).y) - GOY] for j in range(o.PointCount())])
        bb = fp.GetBoundingBox(False)
        geom["courtyards"].append(dict(ref=ref, polys=polys, x=MM(c.x) - GOX, y=MM(c.y) - GOY))
        # centre of the pad cloud (used to decide which way a fine-pitch pad escapes)
        pp = [p.GetPosition() for p in fp.Pads()]
        pcx = sum(p.x for p in pp) / len(pp) if pp else c.x
        pcy = sum(p.y for p in pp) / len(pp) if pp else c.y
        for pad in fp.Pads():
            ls = pad.GetLayerSet()
            onF, onB = ls.Contains(pcbnew.F_Cu), ls.Contains(pcbnew.B_Cu)
            attr = pad.GetAttribute()
            if not (onF or onB) and attr != pcbnew.PAD_ATTRIB_NPTH:
                continue                      # paste-only apertures
            b = pad.GetBoundingBox()
            shape = pad.GetShape(pcbnew.F_Cu if onF else pcbnew.B_Cu)
            geom["pads"].append(dict(
                ref=ref, num=pad.GetNumber(), net=pad.GetNetname(),
                x=MM(pad.GetPosition().x) - GOX, y=MM(pad.GetPosition().y) - GOY,
                x0=MM(b.GetLeft()) - GOX, y0=MM(b.GetTop()) - GOY, x1=MM(b.GetRight()) - GOX, y1=MM(b.GetBottom()) - GOY,
                round=shape in (pcbnew.PAD_SHAPE_CIRCLE, pcbnew.PAD_SHAPE_OVAL),
                drill=MM(max(pad.GetDrillSize().x, pad.GetDrillSize().y)),
                kind={pcbnew.PAD_ATTRIB_PTH: "pth", pcbnew.PAD_ATTRIB_SMD: "smd", pcbnew.PAD_ATTRIB_NPTH: "npth"}.get(attr, "smd"),
                F=onF, B=onB, fcx=MM(pcx) - GOX, fcy=MM(pcy) - GOY))
    os.makedirs(BUILD, exist_ok=True)
    json.dump(geom, open(GEOM, "w"))
    pcbnew.SaveBoard(PCB, board)
    import project_rules
    project_rules.apply(os.path.join(KD, PROJECT + ".kicad_pro"))          # SaveBoard rewrites the project file with defaults, so set the rules after it
    print(f"placed {len(PL.PLACE)} parts + {len(PL.HOLES)} holes, {len(geom['pads'])} pads -> {PCB}")


if __name__ == "__main__":
    main()
