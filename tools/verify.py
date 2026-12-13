"""Export the netlist with kicad-cli and check every intended (ref, pin) -> net assignment."""
import os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import parse, find, find1
from kicad_paths import KICAD_CLI as K, load_design

D = load_design()
KD = getattr(D, "OUT", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "kicad", "amp_board", "rev_a"))
PROJECT = getattr(D, "PROJECT", "guitar_amp")
NET = os.path.join(KD, PROJECT + ".net")
subprocess.run([K, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", NET,
                os.path.join(KD, PROJECT + ".kicad_sch")], check=True, capture_output=True)
nl = parse(open(NET).read())[0]
actual = {}   # (ref, pin) -> kicad net code
names = {}
for net in find(find1(nl, "nets"), "net"):
    code = find1(net, "code")[1]; names[code] = find1(net, "name")[1]
    for node in find(net, "node"):
        actual[(find1(node, "ref")[1], find1(node, "pin")[1])] = code

errors = []
intended = {}
for p in D.PARTS:
    for pin, net in p["pins"].items():
        intended.setdefault(net, set()).add((p["ref"], pin))
code_for_net = {}
for net, nodes in intended.items():
    codes = {actual.get(n) for n in nodes}
    if None in codes:
        errors.append(f"{net}: nodes missing from netlist {[n for n in nodes if n not in actual]}")
    codes.discard(None)
    if len(codes) != 1:
        errors.append(f"{net}: split across kicad nets {[names[c] for c in codes]}")
        continue
    code = codes.pop()
    if code in code_for_net.values():
        other = [k for k, v in code_for_net.items() if v == code]
        errors.append(f"{net}: merged with {other}")
    code_for_net[net] = code
    extra = {n for n, c in actual.items() if c == code} - nodes
    if extra:
        errors.append(f"{net}: unexpected extra nodes {sorted(extra)}")
# every component in netlist must be in design
comps = {find1(c, "ref")[1] for c in find(find1(nl, "components"), "comp")}
missing = {p["ref"] for p in D.PARTS} - comps
if missing:
    errors.append(f"components missing: {missing}")
print(f"{len(intended)} nets, {sum(len(v) for v in intended.values())} pin connections, {len(comps)} components checked")
print("\n".join(errors) if errors else "NETLIST OK: schematic connectivity matches design.py exactly")
sys.exit(1 if errors else 0)
