"""Generate KiCad 10 hierarchical schematic from design.py.

Every pin gets a short wire stub ending in a net label / global label / power symbol,
or a no-connect flag. Connectivity is verified afterwards by verify.py via kicad-cli.
"""
import copy, math, os, sys, uuid
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import parse, dumps, Sym, find, find1
from kicad_paths import KLIB, KFP, load_design

# AMP_DESIGN_DIR selects another board's design.py (default: this folder = Proto 1); that design
# can set OUT (kicad folder), PROJECT, TITLE and BLURB.
D = load_design()
OUT = getattr(D, "OUT", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "kicad", "amp_board", "rev_a"))
PROJECT = getattr(D, "PROJECT", "guitar_amp")
G = 2.54
NS = uuid.UUID("6f1c3a52-6a51-4a3f-9d47-3c1f0b7e2a10")

def uid(*k):  # deterministic UUIDs -> stable diffs between runs
    return str(uuid.uuid5(NS, "/".join(map(str, k))))

Y, N = Sym("yes"), Sym("no")

def fnt(size=1.27):
    return [Sym("font"), [Sym("size"), size, size]]

def eff(size=1.27, justify=None, hide=False):
    e = [Sym("effects"), fnt(size)]
    if justify:
        e.append([Sym("justify")] + [Sym(j) for j in justify.split()])
    if hide:
        e.append([Sym("hide"), Y])
    return e

# ----------------------------------------------------------------------------------------
# Symbol libraries
# ----------------------------------------------------------------------------------------
_libs = {}
def kicad_lib(lib):
    if lib not in _libs:
        _libs[lib] = {s[1]: s for s in find(parse(open(KLIB + lib + ".kicad_sym").read())[0], "symbol")}
    return _libs[lib]

def rename_tree(x, old, new):
    """Rename sub-symbol names old_U_S -> new_U_S."""
    for e in x:
        if isinstance(e, list):
            if e and e[0] == "symbol" and isinstance(e[1], str) and e[1].startswith(old + "_"):
                e[1] = new + e[1][len(old):]
            rename_tree(e, old, new)

def flatten(lib, name):
    s = copy.deepcopy(kicad_lib(lib)[name])
    ext = find1(s, "extends")
    if not ext:
        return s
    parent = flatten(lib, ext[1])
    out = copy.deepcopy(parent)
    out[1] = name
    rename_tree(out, ext[1], name)
    child_props = {p[1]: p for p in find(s, "property")}
    for i, e in enumerate(out):
        if isinstance(e, list) and e and e[0] == "property" and e[1] in child_props:
            out[i] = child_props.pop(e[1])
    # insert remaining child props after last property
    last = max(i for i, e in enumerate(out) if isinstance(e, list) and e and e[0] == "property")
    for p in child_props.values():
        last += 1; out.insert(last, p)
    return out

def custom_lib():
    """guitar_amp library: Daisy Seed + extra power-net symbols."""
    syms = {}
    # ---- Daisy Seed
    left = ["D0/PB12", "D1/SD_D3/PC11", "D2/SD_D2/PC10", "D3/SD_D1/PC9", "D4/SD_D0/PC8", "D5/SD_CMD/PD2",
            "D6/SD_CK/PC12", "D7/PG10", "D8/PG11", "D9/PB4", "D10/PB5", "D11/I2C1_SCL/PB8", "D12/I2C1_SDA/PB9",
            "D13/USART1_TX/PB6", "D14/USART1_RX/PB7", "AUDIO_IN_L", "AUDIO_IN_R", "AUDIO_OUT_L", "AUDIO_OUT_R", "AGND"]
    right = ["3V3A", "A0/D15/PC0", "A1/D16/PA3", "A2/D17/PB1", "A3/D18/PA7", "A4/D19/PA6", "A5/D20/PC1",
             "A6/D21/PC4", "A7/D22/PA5", "A8/D23/PA4", "A9/D24/PA1", "A10/D25/SAI2_SD_B/PA0", "D26/SAI2_SD_A/PD11",
             "D27/SAI2_FS_B/PG9", "A11/D28/SAI2_SCK_B/PA2", "D29/USB_HS_D-/PB14", "D30/USB_HS_D+/PB15",
             "3V3D", "VIN", "DGND"]
    ptype = {16: "passive", 17: "passive", 18: "passive", 19: "passive", 20: "power_in", 21: "power_out",
             38: "power_out", 39: "power_in", 40: "power_in"}
    if getattr(D, "DAISY_SYMBOL_AS_CONNECTOR", False):   # the Seed module: the header is just a connector
        ptype = {n: "passive" for n in range(1, 41)}
    pins = []
    for i, nm in enumerate(left):
        n = i + 1; y = 24.13 - i * G
        pins.append((n, nm, -27.94, y, 0))
    for i, nm in enumerate(right):
        n = 21 + i; y = -24.13 + i * G   # DIP numbering: 21 bottom-right ... 40 top-right
        pins.append((n, nm, 27.94, y, 180))
    body = [Sym("symbol"), "DaisySeed_0_1",
            [Sym("rectangle"), [Sym("start"), -22.86, 26.67], [Sym("end"), 22.86, -26.67],
             [Sym("stroke"), [Sym("width"), 0.254], [Sym("type"), Sym("default")]], [Sym("fill"), [Sym("type"), Sym("background")]]]]
    pinunit = [Sym("symbol"), "DaisySeed_1_1"]
    for n, nm, x, y, a in pins:
        pinunit.append([Sym("pin"), Sym(ptype.get(n, "passive" if getattr(D, "DAISY_SYMBOL_AS_CONNECTOR", False) else "bidirectional")), Sym("line"), [Sym("at"), x, y, a],
                        [Sym("length"), 5.08], [Sym("name"), nm, eff(1.016)], [Sym("number"), str(n), eff(1.016)]])
    def prop(k, v, x, y, hide=False, j=None):
        return [Sym("property"), k, v, [Sym("at"), x, y, 0], eff(1.27, j, hide)]
    syms["DaisySeed"] = [Sym("symbol"), "DaisySeed", [Sym("pin_names"), [Sym("offset"), 1.016]],
        [Sym("exclude_from_sim"), N], [Sym("in_bom"), Y], [Sym("on_board"), Y],
        prop("Reference", "A", -22.86, 27.94, j="left"), prop("Value", "DaisySeed", 22.86, 27.94, j="right"),
        prop("Footprint", "guitar_amp:DaisySeed_Socket", 0, -30, True),
        prop("Datasheet", "https://daisy.audio/hardware/Seed/", 0, -30, True),
        prop("Description", "Electro-Smith Daisy Seed (STM32H750, PCM3060 codec, 64MB SDRAM, 8MB QSPI)", 0, -30, True),
        body, pinunit]
    # ---- extra power symbols cloned from the stock ones
    def clone(src_lib, src, new):
        s = copy.deepcopy(kicad_lib(src_lib)[src])
        def walk(x):
            for i, e in enumerate(x):
                if isinstance(e, list): walk(e)
                elif isinstance(e, str) and not isinstance(e, Sym):
                    if e == src: x[i] = new
                    elif e.startswith(src + "_"): x[i] = new + e[len(src):]
                    elif e == f'Power symbol creates a global label with name "{src}"':
                        x[i] = f'Power symbol creates a global label with name "{new}"'
        walk(s)
        return s
    # ---- TPA6138A2 headphone amp (not in the KiCad library), pinout from TI SLOS704B section 6
    left = [(14, "+INL", "input"), (13, "-INL", "input"), (12, "OUTL", "output"), (1, "+INR", "input"),
            (2, "-INR", "input"), (3, "OUTR", "output"), (5, "~{MUTE}", "input"), (11, "UVP", "input")]
    right = [(9, "VDD", "power_in"), (8, "CP", "passive"), (7, "CN", "passive"), (6, "VSS", "power_out"),
             (4, "GND", "power_in"), (10, "GND", "power_in")]
    tbody = [Sym("symbol"), "TPA6138A2_0_1",
             [Sym("rectangle"), [Sym("start"), -7.62, 11.43], [Sym("end"), 7.62, -11.43],
              [Sym("stroke"), [Sym("width"), 0.254], [Sym("type"), Sym("default")]], [Sym("fill"), [Sym("type"), Sym("background")]]]]
    tpins = [Sym("symbol"), "TPA6138A2_1_1"]
    for i, (n, nm, ty) in enumerate(left):
        tpins.append([Sym("pin"), Sym(ty), Sym("line"), [Sym("at"), -12.7, 8.89 - i * G, 0], [Sym("length"), 5.08],
                      [Sym("name"), nm, eff(1.27)], [Sym("number"), str(n), eff(1.27)]])
    for i, (n, nm, ty) in enumerate(right):
        tpins.append([Sym("pin"), Sym(ty), Sym("line"), [Sym("at"), 12.7, 6.35 - i * G, 180], [Sym("length"), 5.08],
                      [Sym("name"), nm, eff(1.27)], [Sym("number"), str(n), eff(1.27)]])
    syms["TPA6138A2"] = [Sym("symbol"), "TPA6138A2", [Sym("pin_names"), [Sym("offset"), 1.016]],
        [Sym("exclude_from_sim"), N], [Sym("in_bom"), Y], [Sym("on_board"), Y],
        prop("Reference", "U", -7.62, 12.7, j="left"), prop("Value", "TPA6138A2", 7.62, 12.7, j="right"),
        prop("Footprint", "Package_SO:TSSOP-14_4.4x5mm_P0.65mm", 0, -14, True),
        prop("Datasheet", "https://www.ti.com/lit/ds/symlink/tpa6138a2.pdf", 0, -14, True),
        prop("Description", "DirectPath stereo headphone driver, adjustable gain, TSSOP-14", 0, -14, True),
        tbody, tpins]
    syms["+5VA"] = clone("power", "+5V", "+5VA")
    syms["+3V3A"] = clone("power", "+3V3", "+3V3A")
    syms["VSYS"] = clone("power", "+5V", "VSYS")     # battery boards (kicad/full_board)
    syms["VBAT"] = clone("power", "+5V", "VBAT")
    return syms

CUSTOM = custom_lib()

def get_symbol(lib_id):
    lib, name = lib_id.split(":")
    s = copy.deepcopy(CUSTOM[name]) if lib == "guitar_amp" else flatten(lib, name)
    s[1] = lib_id
    return s

def symbol_pins(sym):
    """Return {unit: [pin dicts]} ; unit 0 = common."""
    name = sym[1].split(":")[1]
    units = {}
    for sub in find(sym, "symbol"):
        u, st = sub[1][len(name) + 1:].split("_")
        if st not in ("0", "1"):
            continue
        for p in find(sub, "pin"):
            at = find1(p, "at")
            hide = any(e == "hide" for e in p) or (find1(p, "hide") is not None and find1(p, "hide")[1] == "yes")
            units.setdefault(int(u), []).append(dict(num=find1(p, "number")[1], name=find1(p, "name")[1],
                type=str(p[1]), x=float(at[1]), y=float(at[2]), a=int(float(at[3])) % 360,
                length=float(find1(p, "length")[1]), hidden=hide))
    return units

def symbol_body_extent(sym, unit):
    name = sym[1].split(":")[1]
    xs, ys = [], []
    def walk(x):
        for e in x:
            if isinstance(e, list) and e:
                if e[0] in ("xy", "start", "end", "mid", "center") and len(e) >= 3:
                    try: xs.append(float(e[1])); ys.append(float(e[2]))
                    except ValueError: pass
                if e[0] != "property":
                    walk(e)
    for sub in find(sym, "symbol"):
        u = int(sub[1][len(name) + 1:].split("_")[0])
        if u in (0, unit):
            walk(sub)
    return xs, ys

# ----------------------------------------------------------------------------------------
# Placement + connection objects
# ----------------------------------------------------------------------------------------
NET_SHEETS = {}
for p in D.PARTS:
    for n in p["pins"].values():
        NET_SHEETS.setdefault(n, set()).add(p["sheet"])

def label_kind(net):
    if net in D.POWER_NETS: return "power"
    return "global" if len(NET_SHEETS.get(net, ())) > 1 else "local"

def label_len(net):
    k = label_kind(net)
    if k == "power": return 7.0
    return len(net) * 1.05 + (4.5 if k == "global" else 1.5)

DIRV = {0: (1, 0), 90: (0, -1), 180: (-1, 0), 270: (0, 1)}  # schematic y-down unit vectors for outward angle

def snap(v): return round(v / 1.27) * 1.27

class Sheet:
    def __init__(self, name, title):
        self.name, self.title = name, title
        self.items, self.libsyms = [], {}
        self.uuid = uid("sheet", name)
        self.sheet_sym_uuid = uid("sheetsym", name)

pwr_counter = [0]; flg_counter = [0]

def build_instances(sheet_parts):
    """Expand parts into per-unit placeable instances with geometry."""
    insts = []
    for p in sheet_parts:
        sym = get_symbol(p["lib"])
        upins = symbol_pins(sym)
        all_nums = {pp["num"] for lst in upins.values() for pp in lst}
        for k in p["pins"]:
            if k not in all_nums:
                raise SystemExit(f"{p['ref']}: pin {k} not in symbol {p['lib']} ({sorted(all_nums)})")
        units = sorted(u for u in upins if u != 0) or [0]
        for u in units:
            pins = upins.get(0, []) + (upins.get(u, []) if u != 0 else [])
            if u != 0 and len(units) > 1 and not any(pp["num"] in p["pins"] for pp in upins[u]):
                continue
            insts.append(dict(part=p, sym=sym, unit=max(u, 1), pins=pins))
    return insts

def geometry(inst):
    """Group pins by connection point, decide nets, compute bbox (relative to symbol origin, y-down)."""
    p = inst["part"]; groups = {}
    for pp in inst["pins"]:
        key = (round(pp["x"], 3), round(pp["y"], 3))
        groups.setdefault(key, []).append(pp)
    conns = []
    for (x, y), pl in groups.items():
        nets = {p["pins"][pp["num"]] for pp in pl if pp["num"] in p["pins"]}
        if len(nets) > 1:
            raise SystemExit(f"{p['ref']}: stacked pins {[pp['num'] for pp in pl]} on different nets {nets}")
        out = (pl[0]["a"] + 180) % 360
        if nets:
            conns.append(dict(x=x, y=-y, out=out, net=nets.pop()))
        elif all(pp["hidden"] and pp["type"] == "no_connect" for pp in pl):
            continue
        else:
            conns.append(dict(x=x, y=-y, out=out, net=None))
    xs, ys = symbol_body_extent(inst["sym"], inst["unit"])
    for pp in inst["pins"]:
        xs.append(pp["x"]); ys.append(pp["y"])
    minx, maxx, miny, maxy = min(xs), max(xs), -max(ys), -min(ys)
    ext = {0: 0, 90: 0, 180: 0, 270: 0}
    for c in conns:
        ext[c["out"]] = max(ext[c["out"]], G + (label_len(c["net"]) if c["net"] else 1.5))
    two_pin_vertical = len(conns) <= 3 and all(c["out"] in (90, 270) for c in conns)
    ref_w = max(len(p["ref"]), len(p["value"])) * 1.1 + 3
    if two_pin_vertical:
        bbox = (minx - ext[180] - 1, miny - ext[90], maxx + max(ext[0], ref_w), maxy + ext[270])
    else:
        bbox = (minx - ext[180], miny - ext[90] - 6.5, maxx + ext[0], maxy + ext[270] + 1)
        bbox = (min(bbox[0], minx), bbox[1], max(bbox[2], minx + ref_w), bbox[3])
    inst.update(conns=conns, bbox=bbox, tpv=two_pin_vertical, body=(minx, miny, maxx, maxy))

def sym_instance(sheet, lib_id, ref, value, x, y, unit, pins, props, rot=0, dnp=False, in_bom=True, on_board=True):
    s = [Sym("symbol"), [Sym("lib_id"), lib_id], [Sym("at"), x, y, rot], [Sym("unit"), unit],
         [Sym("exclude_from_sim"), N], [Sym("in_bom"), Y if in_bom else N], [Sym("on_board"), Y if on_board else N],
         [Sym("dnp"), Y if dnp else N], [Sym("uuid"), uid("sym", sheet.name, ref, unit)]]
    for k, v, px, py, hide, j in props:
        s.append([Sym("property"), k, v, [Sym("at"), px, py, 0], eff(1.27, j, hide)])
    for n in pins:
        s.append([Sym("pin"), n, [Sym("uuid"), uid("pin", sheet.name, ref, unit, n)]])
    s.append([Sym("instances"), [Sym("project"), PROJECT,
             [Sym("path"), f"/{ROOT_UUID}/{sheet.sheet_sym_uuid}", [Sym("reference"), ref], [Sym("unit"), unit]]]])
    return s

def add_lib(sheet, lib_id):
    if lib_id not in sheet.libsyms:
        sheet.libsyms[lib_id] = get_symbol(lib_id)

def place_connection(sheet, ref, x0, y0, c, idx):
    """Stub wire + label/power symbol (or no-connect) for a connection point at absolute (x0,y0)."""
    cx, cy = snap(x0 + c["x"]), snap(y0 + c["y"])
    if c["net"] is None:
        sheet.items.append([Sym("no_connect"), [Sym("at"), cx, cy], [Sym("uuid"), uid("nc", sheet.name, ref, idx)]])
        return
    dx, dy = DIRV[c["out"]]
    ex, ey = snap(cx + dx * G), snap(cy + dy * G)
    sheet.items.append([Sym("wire"), [Sym("pts"), [Sym("xy"), cx, cy], [Sym("xy"), ex, ey]],
                        [Sym("stroke"), [Sym("width"), 0], [Sym("type"), Sym("default")]],
                        [Sym("uuid"), uid("w", sheet.name, ref, idx)]])
    net, kind, a = c["net"], label_kind(c["net"]), c["out"]
    just = "left" if a in (0, 90) else "right"
    if kind == "power":
        lib_id = D.POWER_NETS[net]; add_lib(sheet, lib_id)
        is_gnd = net == "GND"
        rot = (a - (270 if is_gnd else 90)) % 360
        pwr_counter[0] += 1
        r = f"#PWR{pwr_counter[0]:03d}"
        vx, vy = ex + dx * (5.5 if not is_gnd else 6), ey + dy * (5.5 if not is_gnd else 6)
        if a in (90, 270):
            vx, vy = ex, ey + (-4.5 if (a == 90) else 6)
        sheet.items.append(sym_instance(sheet, lib_id, r, net, ex, ey, 1, ["1"],
            [("Reference", r, ex, ey, True, None), ("Value", net, vx, vy, is_gnd, None),
             ("Footprint", "", ex, ey, True, None), ("Datasheet", "", ex, ey, True, None),
             ("Description", "", ex, ey, True, None)], rot=rot, in_bom=False, on_board=False))
    elif kind == "global":
        sheet.items.append([Sym("global_label"), net, [Sym("shape"), Sym("passive")], [Sym("at"), ex, ey, a],
            [Sym("fields_autoplaced"), Y], eff(1.27, just), [Sym("uuid"), uid("gl", sheet.name, ref, idx)],
            [Sym("property"), "Intersheetrefs", "${INTERSHEET_REFS}", [Sym("at"), ex, ey, 0], eff(1.27, just, True)]])
    else:
        sheet.items.append([Sym("label"), net, [Sym("at"), ex, ey, a], [Sym("fields_autoplaced"), Y],
            eff(1.27, just + " bottom"), [Sym("uuid"), uid("lb", sheet.name, ref, idx)]])

PAPERS = [("A3", 420, 297), ("A2", 594, 420), ("A1", 841, 594)]

def layout(sheet, insts):
    for paper, W, H in PAPERS:
        margin, gap = 15.24, 12.7
        x, rowtop, rowh = margin, margin + 5, 0
        pos = []
        for inst in insts:
            bx0, by0, bx1, by1 = inst["bbox"]
            w, h = bx1 - bx0, by1 - by0
            if x + w > W - margin and x > margin:
                x, rowtop, rowh = margin, rowtop + rowh + gap * 1.5, 0
            ox = math.ceil((x - bx0) / G) * G
            oy = math.ceil((rowtop - by0) / G) * G
            pos.append((ox, oy))
            x = ox + bx1 + gap
            rowh = max(rowh, oy + by1 - rowtop)
        notes_y = rowtop + rowh + 8
        if notes_y + 6 * len(D.NOTES.get(sheet.name, [])) < H - 40:
            return paper, pos, notes_y
    raise SystemExit("sheet too big: " + sheet.name)

def build_sheet(name, title):
    sheet = Sheet(name, title)
    parts = [p for p in D.PARTS if p["sheet"] == name]
    insts = build_instances(parts)
    for net in D.PWR_FLAGS.get(name, []):
        flg_counter[0] += 1
        insts.append(dict(part=dict(ref=f"#FLG{flg_counter[0]:02d}", lib="power:PWR_FLAG", value="PWR_FLAG", fp="",
                                    pins={"1": net}, dnp=False, flag=True),
                          sym=get_symbol("power:PWR_FLAG"), unit=1, pins=symbol_pins(get_symbol("power:PWR_FLAG"))[0]))
    for inst in insts:
        geometry(inst)
    paper, pos, notes_y = layout(sheet, insts)
    for inst, (ox, oy) in zip(insts, pos):
        p = inst["part"]; add_lib(sheet, p["lib"])
        flag = p.get("flag")
        minx, miny, maxx, maxy = inst["body"]
        if flag:
            props = [("Reference", p["ref"], ox, oy - 5, True, None), ("Value", "PWR_FLAG", ox, oy - 3.5, False, None)]
        elif inst["tpv"]:
            props = [("Reference", p["ref"], ox + maxx + 1.5, oy - 1.27, False, "left"),
                     ("Value", p["value"], ox + maxx + 1.5, oy + 1.27, False, "left")]
        else:
            bx0, by0 = inst["bbox"][0], inst["bbox"][1]
            props = [("Reference", p["ref"], ox + bx0, oy + by0 + 2.5, False, "left"),
                     ("Value", p["value"], ox + bx0, oy + by0 + 5, False, "left")]
        if not flag:
            props += [("Footprint", p["fp"], ox, oy, True, None), ("Datasheet", "~", ox, oy, True, None),
                      ("Description", p["desc"], ox, oy, True, None), ("MPN", p["mpn"], ox, oy, True, None), ("LCSC Part #", p.get("lcsc", ""), ox, oy, True, None),
                      ("AliExpress search", p["ali"], ox, oy, True, None)]
            if p.get("note"):
                props.append(("Notes", p["note"], ox, oy, True, None))
        else:
            props += [("Footprint", "", ox, oy, True, None), ("Datasheet", "", ox, oy, True, None)]
        pinnums = sorted({pp["num"] for pp in inst["pins"]})
        sheet.items.append(sym_instance(sheet, p["lib"], p["ref"], p["value"], ox, oy, inst["unit"], pinnums, props,
                                        dnp=p.get("dnp", False), in_bom=not flag, on_board=not flag))
        for i, c in enumerate(inst["conns"]):
            place_connection(sheet, f"{p['ref']}.{inst['unit']}", ox, oy, c, i)
    y = notes_y
    for i, line in enumerate(D.NOTES.get(name, [])):
        sheet.items.append([Sym("text"), line, [Sym("exclude_from_sim"), N], [Sym("at"), 15.24, y, 0],
                            eff(2.0 if i == 0 else 1.6, "left bottom"), [Sym("uuid"), uid("txt", name, i)]])
        y += 4.5 if i else 6
    sheet.paper = paper
    return sheet

def write_sch(path, uuid_, paper, title, libsyms, items, extra=()):
    doc = [Sym("kicad_sch"), [Sym("version"), 20250114], [Sym("generator"), "eeschema"],
           [Sym("generator_version"), "9.0"], [Sym("uuid"), uuid_], [Sym("paper"), paper],
           [Sym("title_block"), [Sym("title"), title], [Sym("date"), "2026-11-05"], [Sym("rev"), getattr(D, "REV", "P1")],
            [Sym("company"), getattr(D, "COMPANY", "Pocket guitar amp - Proto 1 (simplified Daisy Seed carrier)")]],
           [Sym("lib_symbols")] + list(libsyms)] + list(items) + list(extra)
    open(path, "w", newline="\n").write(dumps(doc) + "\n")

ROOT_UUID = uid("root")

def main():
    os.makedirs(OUT, exist_ok=True)
    # footprint sanity check
    missing = []
    for p in D.PARTS:
        lib, fp = p["fp"].split(":")
        base = os.path.join(OUT, "") if lib == PROJECT else KFP
        if not os.path.exists(f"{base}{lib}.pretty/{fp}.kicad_mod"):
            missing.append(f"{p['ref']}: {p['fp']}")
    if missing:
        raise SystemExit("Missing footprints:\n" + "\n".join(missing))
    refs = [p["ref"] for p in D.PARTS]
    dup = {r for r in refs if refs.count(r) > 1}
    if dup:
        raise SystemExit(f"duplicate refs {dup}")
    sheets = [build_sheet(n, t) for n, t in D.SHEETS]
    for s in sheets:
        write_sch(os.path.join(OUT, f"{s.name}.kicad_sch"), s.uuid, s.paper, s.title,
                  [s.libsyms[k] for k in sorted(s.libsyms)], s.items)
    # root sheet with sheet symbols
    items = []
    for i, s in enumerate(sheets):
        x, y = 30 + (i % 3) * 80, 40 + (i // 3) * 50
        items.append([Sym("sheet"), [Sym("at"), x, y], [Sym("size"), 60.96, 25.4], [Sym("exclude_from_sim"), N],
            [Sym("in_bom"), Y], [Sym("on_board"), Y], [Sym("dnp"), N], [Sym("fields_autoplaced"), Y],
            [Sym("stroke"), [Sym("width"), 0.1524], [Sym("type"), Sym("solid")]],
            [Sym("fill"), [Sym("color"), 0, 0, 0, 0.0]], [Sym("uuid"), s.sheet_sym_uuid],
            [Sym("property"), "Sheetname", s.title, [Sym("at"), x, y - 0.7, 0], eff(1.27, "left bottom")],
            [Sym("property"), "Sheetfile", f"{s.name}.kicad_sch", [Sym("at"), x, y + 26, 0], eff(1.27, "left top")],
            [Sym("instances"), [Sym("project"), PROJECT, [Sym("path"), f"/{ROOT_UUID}", [Sym("page"), str(i + 2)]]]]])
    blurb = getattr(D, "BLURB", None) or ["POCKET GUITAR HEADPHONE AMP / MODELER - Proto 1 (simplified Daisy Seed carrier)",
             "Guitar 1/4in -> 1 MOhm buffer -> Daisy Seed (STM32H750 + codec) -> TPA6138A2 -> 3.5 mm headphones / line",
             "ESP32-WROOM-32E: Bluetooth LE control (amp model / settings) over UART; I2S wired for later A2DP",
             "Power: USB-C 5 V only (no battery) -> Schottky -> Daisy VIN ; AP2112K LDO -> 3.3 V",
             "Full battery version (charger, converters, microSD, line out): see kicad/full_board/"]
    for i, line in enumerate(blurb):
        items.append([Sym("text"), line, [Sym("exclude_from_sim"), N], [Sym("at"), 30, 150 + i * 6, 0],
                      eff(2.0 if i == 0 else 1.6, "left bottom"), [Sym("uuid"), uid("roottxt", i)]])
    write_sch(os.path.join(OUT, f"{PROJECT}.kicad_sch"), ROOT_UUID, "A4", getattr(D, "TITLE", "Pocket guitar amp - top"), [], items,
              extra=[[Sym("sheet_instances"), [Sym("path"), "/", [Sym("page"), "1"]]]])
    # custom symbol library + tables + project
    lib = [Sym("kicad_symbol_lib"), [Sym("version"), 20241209], [Sym("generator"), "gen_sch.py"]] + \
          [CUSTOM[k] for k in getattr(D, "CUSTOM_SYMBOLS", ("DaisySeed", "TPA6138A2", "+5VA", "+3V3A"))]
    open(os.path.join(OUT, "guitar_amp.kicad_sym"), "w", newline="\n").write(dumps(lib) + "\n")
    open(os.path.join(OUT, "sym-lib-table"), "w").write(
        '(sym_lib_table\n\t(version 7)\n\t(lib (name "guitar_amp") (type "KiCad") (uri "${KIPRJMOD}/guitar_amp.kicad_sym") (options "") (descr "Daisy Seed + extra power symbols"))\n)\n')
    pro = os.path.join(OUT, f"{PROJECT}.kicad_pro")
    if not os.path.exists(pro):
        open(pro, "w").write('{\n  "meta": {"filename": "%s.kicad_pro", "version": 3},\n  "sheets": []\n}\n' % PROJECT)
    print("wrote", [s.name + ":" + s.paper for s in sheets])

if __name__ == "__main__":
    main()
