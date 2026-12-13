"""Project footprint library (kicad/guitar_amp.pretty), derived from the stock KiCad footprints:
  DaisySeed_Socket            DIP-40 socket pads, courtyard split into two strips (parts may sit under the Daisy)
  ESP32-WROOM-32E_NoVias      stock footprint minus the 0.2 mm thermal vias (board minimum drill is 0.3 mm)
  Jack_3.5mm_CUI_SJ1-352xN    stock footprints minus their Edge.Cuts notch (the board outline draws it)
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import parse, dumps, Sym, find1
KFP = "/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints/"
OUT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "kicad", "guitar_amp.pretty"))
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
print("wrote", sorted(os.listdir(OUT)))
