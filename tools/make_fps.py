"""Project footprint library (kicad/guitar_amp.pretty), derived from the stock KiCad footprints:
  DaisySeed_Socket            DIP-40 socket pads, courtyard split into two strips (parts may sit under the Daisy)
  ESP32-WROOM-32E_NoVias      stock footprint minus the 0.2 mm thermal vias (board minimum drill is 0.3 mm)
  Jack_3.5mm_CUI_SJ1-352xN    stock footprints minus their Edge.Cuts notch (the board outline draws it)
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import parse, dumps, Sym, find1
KFP = "/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints/"
OUT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "kicad", "amp_board", "rev_a", "guitar_amp.pretty"))
os.makedirs(OUT, exist_ok=True)

def layer_of(e):
    l = find1(e, "layer")
    return l[1] if l else None

def is_graphic(e):
    return isinstance(e, list) and e and str(e[0]).startswith("fp_") and e[0] != "fp_text"

def rect(layer, x0, y0, x1, y1, w):
    return [Sym("fp_rect"), [Sym("start"), x0, y0], [Sym("end"), x1, y1],
            [Sym("stroke"), [Sym("width"), w], [Sym("type"), Sym("solid")]], [Sym("fill"), Sym("no")], [Sym("layer"), layer]]

def derive(src, name, keep, add=(), descr=None):
    fp = [e for e in parse(open(KFP + src + ".kicad_mod").read())[0] if keep(e)]
    fp[1] = name
    fp += list(add)
    if descr:
        for e in fp:
            if isinstance(e, list) and e and e[0] == "descr":
                e[1] = descr
    open(os.path.join(OUT, name + ".kicad_mod"), "w").write(dumps(fp) + "\n")

strips = []
for x in (0, 15.24):
    strips += [rect("F.CrtYd", x - 1.55, -1.6, x + 1.55, 49.86, 0.05), rect("F.SilkS", x - 1.33, -1.39, x + 1.33, 49.65, 0.12)]
strips.append(rect("F.Fab", -1.38, -1.5, 16.62, 49.6, 0.1))     # Daisy Seed body 18 x 51 mm
derive("Package_DIP.pretty/DIP-40_W15.24mm_Socket", "DaisySeed_Socket",
       lambda e: not (is_graphic(e) and layer_of(e) in ("F.CrtYd", "F.SilkS")), strips,
       "Electro-Smith Daisy Seed on two 1x20 2.54 mm sockets, 15.24 mm apart. Courtyard = socket strips only.")

def not_thermal_via(e):
    if isinstance(e, list) and e and e[0] == "pad" and e[2] == "thru_hole":
        d = find1(e, "drill")
        return not (d and float(d[1]) < 0.3)
    return True
derive("RF_Module.pretty/ESP32-WROOM-32E", "ESP32-WROOM-32E_NoVias", not_thermal_via)

for n in ("3525N", "3523N"):
    derive(f"Connector_Audio.pretty/Jack_3.5mm_CUI_SJ1-{n}_Horizontal", f"Jack_3.5mm_CUI_SJ1-{n}_Horizontal",
           lambda e: not (is_graphic(e) and layer_of(e) == "Edge.Cuts"))

# ---- fabrication fixes on the derived footprints ----
def set_drills(name, fix):
    path = os.path.join(OUT, name + ".kicad_mod")
    fp = parse(open(path).read())[0]
    for e in fp:
        if isinstance(e, list) and e and e[0] == "pad":
            d = find1(e, "drill")
            if d:
                e[e.index(d)] = fix(d)
    open(path, "w").write(dumps(fp) + "\n")
# Daisy sockets: 1.1 mm holes on 1.7 mm pads, as in Electro-Smith's own DAISY_SEED footprint (DaisyKiCad library).
set_drills("DaisySeed_Socket", lambda d: [Sym("drill"), 1.1])
_p = os.path.join(OUT, "DaisySeed_Socket.kicad_mod"); _fp = parse(open(_p).read())[0]
for _e in _fp:
    if isinstance(_e, list) and _e and _e[0] == "pad":
        _s = find1(_e, "size"); _e[_e.index(_s)] = [Sym("size"), 1.7, 1.7]
open(_p, "w").write(dumps(_fp) + "\n")
# 3.5 mm jacks: JLCPCB's minimum plated slot width is 0.5 mm; widen the 0.4 mm slots (pads stay 1.2 x 2.2).
def widen(d):
    if len(d) == 4 and d[1] == "oval":
        w, h = float(d[2]), float(d[3])
        return [Sym("drill"), Sym("oval"), max(w, 0.5) if w < h else w, max(h, 0.5) if h < w else h]
    return d
for n in ("3525N", "3523N"):
    set_drills(f"Jack_3.5mm_CUI_SJ1-{n}_Horizontal", widen)
# ---- footprints using the manufacturers' STEP models (downloaded via SamacSys, kept in kicad/guitar_amp.3dshapes) ----
# Pads are KiCad's (checked against the Neutrik and Alps drawings); only the 3D model changes.
# rotate = KiCad angles (applied X then Z); offset = model origin in the footprint's 3D frame (y up), mm.
def with_model(e, path, offset, rotate):
    if isinstance(e, list) and e and e[0] == "model":
        return [Sym("model"), path, [Sym("offset"), [Sym("xyz")] + list(offset)],
                [Sym("scale"), [Sym("xyz"), 1, 1, 1]], [Sym("rotate"), [Sym("xyz")] + list(rotate)]]
    return e

def derive_model(src, name, path, offset, rotate):
    fp = [with_model(e, path, offset, rotate) for e in parse(open(KFP + src + ".kicad_mod").read())[0]]
    fp[1] = name
    open(os.path.join(OUT, name + ".kicad_mod"), "w").write(dumps(fp) + "\n")

# NMJ4HCD2: model pins at x 4.0 (sleeve, front) / 16.7 (tip, rear), z +-8.1, legs along -y, seating plane y = -7.92
derive_model("Connector_Audio.pretty/Jack_6.35mm_Neutrik_NMJ4HCD2_Horizontal", "Jack_6.35mm_Neutrik_NMJ4HCD2_Horizontal",
             "${KIPRJMOD}/guitar_amp.3dshapes/NMJ4HCD2.stp", (16.7, -8.115, 7.92), (-90, 0, 180))
# RK09K1130A5R: this STEP is the straight-pin version (pins and legs point straight back), so only body and shaft are aligned:
# body rear ~1 mm behind the pin row, front frame on the mounting-slot line (Alps drawing), shaft beyond
derive_model("Potentiometer_THT.pretty/Potentiometer_Alps_RK09K_Single_Vertical", "Potentiometer_Alps_RK09K_Single_Vertical",
             "${KIPRJMOD}/guitar_amp.3dshapes/RK09K1130A5R.stp", (8.0, -2.5, 7.15), (-90, 0, 90))
print("wrote", sorted(os.listdir(OUT)))
