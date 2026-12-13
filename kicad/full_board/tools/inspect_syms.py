import sys
sys.path.insert(0, sys.path[0])
from sexp import parse, find, find1
LIB = "/Applications/KiCad/KiCad.app/Contents/SharedSupport/symbols/"
cache = {}
def load(lib):
    if lib not in cache:
        cache[lib] = {s[1]: s for s in find(parse(open(LIB + lib + ".kicad_sym").read())[0], "symbol")}
    return cache[lib]
for full in sys.argv[1:]:
    lib, name = full.split(":")
    s = load(lib)[name]
    ext = find1(s, "extends")
    props = {p[1]: p[2] for p in find(s, "property")}
    base = load(lib)[ext[1]] if ext else s
    print("=====", full, "extends", ext[1] if ext else "-", "| FP:", props.get("Footprint"), "|", props.get("Description", "")[:90])
    for sub in find(base, "symbol"):
        for p in find(sub, "pin"):
            at = find1(p, "at"); nm = find1(p, "name")[1]; num = find1(p, "number")[1]
            hid = "H" if any(e == "hide" for e in p) or (find1(p, "hide") and find1(p, "hide")[1] == "yes") else ""
            print(f"  {sub[1]:28s} {num:>4s} {nm:14s} {p[1]:12s} at={at[1:]} {hid}")
