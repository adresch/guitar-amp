"""PCB stage 2 (system python + numpy): grid router.

Stack-up:  F.Cu  signals + local power, GND pour
           In1   solid GND plane
           In2   solid +3V3 plane
           B.Cu  signals + local power, GND pour

* GND and +3V3 pads only get a short fan-out track to a via (the planes do the rest).
* Every other net is routed as a tree on F/B with an A* maze search on a 0.1 mm grid.
* Power nets use 0.5 mm tracks and neck down to 0.2 mm only where a wide track does not fit.
* Fine-pitch pads (QFN, USB-C) first get a straight 0.2 mm escape stub.

Reads tools/build/geom.json, writes tools/build/routes.json.
"""
import heapq, json, math, os, sys, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
B = os.path.join(HERE, "build")
if os.environ.get("AMP_DESIGN_DIR"):          # another board: its placement.py, build/<project>_geom.json
    import importlib.util
    _spec = importlib.util.spec_from_file_location("placement", os.path.join(os.path.abspath(os.environ["AMP_DESIGN_DIR"]), "placement.py"))
    PL = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(PL)
    GEOM, ROUTES = os.path.join(B, PL.PROJECT + "_geom.json"), os.path.join(B, PL.PROJECT + "_routes.json")
else:
    import placement as PL
    GEOM, ROUTES = os.path.join(B, "geom.json"), os.path.join(B, "routes.json")
ROUTES = os.environ.get("ROUTES_OUT", ROUTES)         # several seeds can run side by side
g = json.load(open(GEOM))
W, H = g["W"], g["H"]
G = 0.1
NX, NY = int(round(W / G)) + 1, int(round(H / G)) + 1
N = NX * NY

CL = 0.2                       # router clearance (design rule is 0.15: the difference absorbs grid rounding)
W_SIG, W_PWR, VIA_D, VIA_DRILL = 0.2, 0.5, 0.6, 0.3
R_SIG, R_PWR, R_VIA = CL + W_SIG / 2, CL + W_PWR / 2, CL + VIA_D / 2
EDGE = 0.45                    # copper to board edge
PLANES = {"GND", "+3V3"}
POWER = {"VBUS", "+5V", "+5VA", "+3V3A"}
POWER_SUFFIX = ("/+3V3_HP",)
F, BK, INNER = 0, 1, 2
LNAME = {F: "F", BK: "B"}

def is_power(n):
    return n in POWER or n.endswith(POWER_SUFFIX)

# ---------------------------------------------------------------------------------------------
# nets / pads
# ---------------------------------------------------------------------------------------------
pads = g["pads"]
netid = {}
for p in pads:
    if p["net"] and p["net"] not in netid:
        netid[p["net"]] = len(netid) + 1
NC = -1

# owner maps: 0 free, >0 only that net may use the cell, -1 blocked
own_sig = np.zeros((2, NY, NX), np.int16)
own_pwr = np.zeros((2, NY, NX), np.int16)
own_via = np.zeros((3, NY, NX), np.int16)       # F, B, inner layers
novia = np.zeros((NY, NX), bool)                # no via-in-pad, hole-to-hole spacing
XS = np.arange(NX) * G
YS = np.arange(NY) * G

def _apply(arr, j0, j1, i0, i1, mask, net):
    sub = arr[j0:j1, i0:i1]
    if net <= 0:
        sub[mask] = -1
    else:
        conflict = mask & (sub != 0) & (sub != net)
        sub[mask & (sub == 0)] = net
        sub[conflict] = -1

def _win(x0, y0, x1, y1):
    i0 = max(0, int(math.floor(x0 / G))); i1 = min(NX, int(math.ceil(x1 / G)) + 1)
    j0 = max(0, int(math.floor(y0 / G))); j1 = min(NY, int(math.ceil(y1 / G)) + 1)
    return i0, i1, j0, j1

def box_dist(cx, cy, hx, hy, rc, i0, i1, j0, j1):
    X = np.abs(XS[i0:i1] - cx)[None, :]; Y = np.abs(YS[j0:j1] - cy)[:, None]
    return np.hypot(np.maximum(X - (hx - rc), 0), np.maximum(Y - (hy - rc), 0)) - rc

def seg_dist(x1, y1, x2, y2, i0, i1, j0, j1):
    X = XS[i0:i1][None, :]; Y = YS[j0:j1][:, None]
    dx, dy = x2 - x1, y2 - y1
    L2 = dx * dx + dy * dy
    if L2 < 1e-12:
        return np.hypot(X - x1, Y - y1)
    t = np.clip(((X - x1) * dx + (Y - y1) * dy) / L2, 0, 1)
    return np.hypot(X - (x1 + t * dx), Y - (y1 + t * dy))

EPS = 1e-6
def stamp(dfun, bbox, half, net, layers, inner=False, extra=0.0):
    """Mark an obstacle (dfun = distance to its centre shape, half = its half-width) in all maps."""
    x0, y0, x1, y1 = bbox
    m = R_VIA + half + extra + G
    i0, i1, j0, j1 = _win(x0 - m, y0 - m, x1 + m, y1 + m)
    if i0 >= i1 or j0 >= j1:
        return
    d = dfun(i0, i1, j0, j1) - half - extra
    for L in layers:
        _apply(own_sig[L], j0, j1, i0, i1, d < R_SIG - EPS, net)
        _apply(own_pwr[L], j0, j1, i0, i1, d < R_PWR - EPS, net)
        _apply(own_via[L], j0, j1, i0, i1, d < R_VIA - EPS, net)
    if inner:
        _apply(own_via[INNER], j0, j1, i0, i1, d < R_VIA - EPS, net)

def stamp_box(cx, cy, hx, hy, rc, net, layers, inner=False, extra=0.0):
    stamp(lambda i0, i1, j0, j1: box_dist(cx, cy, hx, hy, rc, i0, i1, j0, j1), (cx - hx, cy - hy, cx + hx, cy + hy), 0.0, net, layers, inner, extra)

def stamp_seg(x1, y1, x2, y2, w, net, layer):
    stamp(lambda i0, i1, j0, j1: seg_dist(x1, y1, x2, y2, i0, i1, j0, j1), (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)), w / 2, net, [layer])

def stamp_novia(cx, cy, hx, hy, rc, r):
    i0, i1, j0, j1 = _win(cx - hx - r, cy - hy - r, cx + hx + r, cy + hy + r)
    novia[j0:j1, i0:i1] |= box_dist(cx, cy, hx, hy, rc, i0, i1, j0, j1) < r - EPS

vias, tracks = [], []
via_at = {}                                     # cell index -> net id

def add_via(x, y, net):
    stamp_box(x, y, VIA_D / 2, VIA_D / 2, VIA_D / 2, net, [F, BK], inner=True)
    stamp_novia(x, y, 0, 0, 0, VIA_DRILL + 0.25 + 0.15)          # hole-to-hole
    vias.append(dict(net=net, x=round(x, 4), y=round(y, 4)))
    via_at[rnd(y) * NX + rnd(x)] = net

def add_track(x1, y1, x2, y2, w, net, layer):
    if abs(x1 - x2) < 1e-9 and abs(y1 - y2) < 1e-9:
        return
    stamp_seg(x1, y1, x2, y2, w, net, layer)
    tracks.append(dict(net=net, layer=LNAME[layer], x1=round(x1, 4), y1=round(y1, 4), x2=round(x2, 4), y2=round(y2, 4), w=w))

# ---- board edge, notches --------------------------------------------------------------------
for arr, half in ((own_sig, W_SIG / 2), (own_pwr, W_PWR / 2), (own_via, VIA_D / 2)):
    e = int(math.ceil((EDGE + half) / G - 1e-9))
    arr[:, :e, :] = -1; arr[:, -e:, :] = -1; arr[:, :, :e] = -1; arr[:, :, -e:] = -1
ol = g["outline"]
xs_ = sorted({p[0] for p in ol}); ys_ = sorted({p[1] for p in ol})
# notches = rectangles cut into the W x H rectangle (derived from the outline's interior vertices)
notches = []
for i in range(len(ol)):
    a, b_, c, d = ol[i], ol[(i + 1) % len(ol)], ol[(i + 2) % len(ol)], ol[(i + 3) % len(ol)]
    on_edge = lambda p: p[0] in (0, W) or p[1] in (0, H)
    if on_edge(a) and not on_edge(b_) and not on_edge(c) and on_edge(d):
        notches.append((min(a[0], b_[0], c[0], d[0]), min(a[1], b_[1], c[1], d[1]), max(a[0], b_[0], c[0], d[0]), max(a[1], b_[1], c[1], d[1])))
for x0, y0, x1, y1 in notches:
    stamp_box((x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2, 0, NC, [F, BK], inner=True, extra=EDGE - CL)
for k in g.get("keepouts", []):
    layers = [F, BK] if k[0] == "all" else [F if k[0] == "F" else BK]
    stamp_box((k[1] + k[3]) / 2, (k[2] + k[4]) / 2, (k[3] - k[1]) / 2, (k[4] - k[2]) / 2, 0, NC, layers, inner=(k[0] == "all"))

# ---- pads -----------------------------------------------------------------------------------
def rnd(v):
    """Consistent rounding (python's round() is banker's rounding: it would squeeze pads sitting on x.x5)."""
    return int(math.floor(v / G + 0.5 + 1e-6))

def node(x, y):
    return rnd(x), rnd(y)

for p in pads:
    cx, cy = (p["x0"] + p["x1"]) / 2, (p["y0"] + p["y1"]) / 2
    hx, hy = (p["x1"] - p["x0"]) / 2, (p["y1"] - p["y0"]) / 2
    rc = min(hx, hy) if p["round"] else 0.0
    nid = netid.get(p["net"], NC)
    p["nid"] = nid
    if p["kind"] == "npth":
        r = p["drill"] / 2
        stamp_box(p["x"], p["y"], r, r, r, NC, [F, BK], inner=True, extra=0.1)
        stamp_novia(p["x"], p["y"], 0, 0, 0, r + 0.25 + VIA_DRILL / 2 + 0.1)
    elif p["kind"] == "pth":
        stamp_box(cx, cy, hx, hy, rc, nid, [F, BK], inner=True)
        stamp_novia(cx, cy, hx, hy, rc, VIA_D / 2 + 0.15)
    else:
        stamp_box(cx, cy, hx, hy, rc, nid, [F if p["F"] else BK])
        stamp_novia(cx, cy, hx, hy, rc, VIA_D / 2 + 0.15)

# ---- escape stubs for fine-pitch pads ---------------------------------------------------------
byref = {}
for p in pads:
    byref.setdefault(p["ref"], []).append(p)
STUB = 0.7
PRE_PADS = {tuple(q) for pr in getattr(PL, "PREROUTES", []) for q in pr["pads"]}
def has_ep(ref, net):
    return ref.startswith("U") and any(q["net"] == net and q["kind"] == "smd" and min(q["x1"] - q["x0"], q["y1"] - q["y0"]) >= 1.4
                                       for q in byref[ref])
via_resv = np.zeros((NY, NX), np.int16)          # keep other nets' vias away from fine-pitch escapes
for p in pads:
    p["term"] = None
    if p["nid"] <= 0 or p["kind"] != "smd":
        continue
    w, h = p["x1"] - p["x0"], p["y1"] - p["y0"]
    if p["net"] in PLANES and has_ep(p["ref"], p["net"]) and min(w, h) < 1.4:
        continue
    if (p["ref"], p["num"]) in PRE_PADS:
        continue                                 # ground pins of a QFN go straight inwards to the exposed pad
    if (min(w, h) <= 0.4 or p["ref"] == "J2") and len(byref[p["ref"]]) >= 6 and not p["net"].startswith("unconnected-"):
        if w > h:
            s = 1 if p["x"] > p["fcx"] else -1
            ex = p["x"] + s * (w / 2 + STUB)
            ix = int(math.ceil(ex / G - 1e-9)) if s > 0 else int(math.floor(ex / G + 1e-9))
            iy = rnd(p["y"])
        else:
            s = 1 if p["y"] > p["fcy"] else -1
            ey = p["y"] + s * (h / 2 + STUB)
            iy = int(math.ceil(ey / G - 1e-9)) if s > 0 else int(math.floor(ey / G + 1e-9))
            ix = rnd(p["x"])
        p["term"] = (ix, iy)
for p in pads:                       # stamp after all terminals are known
    if p["term"]:
        add_track(p["x"], p["y"], p["term"][0] * G, p["term"][1] * G, W_SIG, p["nid"], F)
        tx, ty = p["term"][0] * G, p["term"][1] * G
        i0, i1, j0, j1 = _win(tx - 0.9, ty - 0.9, tx + 0.9, ty + 0.9)
        _apply(via_resv, j0, j1, i0, i1, box_dist(tx, ty, 0, 0, 0, i0, i1, j0, j1) < 0.8, p["nid"])

# ---- vias inside exposed pads of plane nets ----------------------------------------------------
connected = {n: set() for n in PLANES}          # cells already tied to the plane (F layer)
for p in pads:
    if p["kind"] != "smd" or p["net"] not in PLANES:
        continue
    w, h = p["x1"] - p["x0"], p["y1"] - p["y0"]
    pts = []
    if min(w, h) >= 1.4 and p["ref"].startswith("U"):
        nxv = max(1, int((w - 0.9) / 1.2) + 1); nyv = max(1, int((h - 0.9) / 1.2) + 1)
        for a in range(nxv):
            for b_ in range(nyv):
                pts.append((p["x"] + (a - (nxv - 1) / 2) * 1.3, p["y"] + (b_ - (nyv - 1) / 2) * 1.3))
    elif p["ref"] == "U8" and p["num"] == "39":
        grp = [q for q in byref["U8"] if q["num"] == "39"]
        xs = sorted({round(q["x"], 2) for q in grp}); ys = sorted({round(q["y"], 2) for q in grp})
        if (xs.index(round(p["x"], 2)) + ys.index(round(p["y"], 2))) % 2 == 0:
            pts.append((p["x"], p["y"]))
        p["ep"] = True
    for x, y in pts:
        add_via(x, y, p["nid"])
        p["ep"] = True
        connected[p["net"]].add(node(x, y)[1] * NX + node(x, y)[0])
for p in pads:                                   # through-hole pads touch the planes directly
    if p["kind"] == "pth" and p["net"] in PLANES:
        connected[p["net"]].add(node(p["x"], p["y"])[1] * NX + node(p["x"], p["y"])[0])
for p in pads:                                   # all U8 pad-39 squares are one copper island in the module
    if p.get("ep"):
        for ix in range(int(math.ceil((p["x0"] + 0.1) / G)), int(math.floor((p["x1"] - 0.1) / G)) + 1):
            for iy in range(int(math.ceil((p["y0"] + 0.1) / G)), int(math.floor((p["y1"] - 0.1) / G)) + 1):
                connected[p["net"]].add(iy * NX + ix)

# ---- hand-made pre-routes ----------------------------------------------------------------------
pre_groups = {}                                  # net -> list of (set of (ref, num), [extra source states (L, ix, iy)])
LID = {"F": F, "B": BK}
for pr in getattr(PL, "PREROUTES", []):
    nid = netid[pr["net"]]
    pts = pr["pts"]
    for a_, b_ in zip(pts, pts[1:]):
        add_track(a_[1], a_[2], b_[1], b_[2], W_SIG, nid, LID[a_[0]])
    ex, ey = rnd(pts[-1][1]), rnd(pts[-1][2])
    extra = [(LID[pts[-1][0]], ex, ey)]
    if pr.get("via"):
        add_via(ex * G, ey * G, nid)
        extra = [(F, ex, ey), (BK, ex, ey)]
    pre_groups.setdefault(pr["net"], []).append(({tuple(q) for q in pr["pads"]}, extra))

# ---------------------------------------------------------------------------------------------
# search
# ---------------------------------------------------------------------------------------------
STEP = [(1, 0, 10), (-1, 0, 10), (0, 1, 10), (0, -1, 10), (1, 1, 14), (1, -1, 14), (-1, 1, 14), (-1, -1, 14)]
VIA_COST = 350
NARROW_MULT = 3
TURN = 3

def passmaps(nid, wide):
    sig = ((own_sig == 0) | (own_sig == nid))
    out = []
    for L in (F, BK):
        if wide:
            pw = ((own_pwr[L] == 0) | (own_pwr[L] == nid))
            cost = np.where(pw, 1, np.where(sig[L], NARROW_MULT, 0)).astype(np.uint8)
        else:
            cost = sig[L].astype(np.uint8)
        out.append(cost.tobytes())
    vok = ((own_via[0] == 0) | (own_via[0] == nid)) & ((own_via[1] == 0) | (own_via[1] == nid)) & \
          ((own_via[2] == 0) | (own_via[2] == nid)) & ~novia & ((via_resv == 0) | (via_resv == nid))
    return out, vok.astype(np.uint8).tobytes()

def astar(nid, sources, targets, goal, wide, free_change, layers=(F, BK), margin=None, lcost=(1.0, 1.15)):
    """sources: list of (L, ix, iy); targets: set of state ids; goal: (ix, iy) heuristic anchor."""
    cost, vok = passmaps(nid, wide)
    gx, gy = goal
    if margin is None:
        x0, x1, y0, y1 = 0, NX - 1, 0, NY - 1
    else:
        xs = [s[1] for s in sources] + [gx]; ys = [s[2] for s in sources] + [gy]
        m = int(margin / G)
        x0, x1 = max(0, min(xs) - m), min(NX - 1, max(xs) + m)
        y0, y1 = max(0, min(ys) - m), min(NY - 1, max(ys) + m)
    best, came, heap = {}, {}, []
    for (L, ix, iy) in sources:
        sid = L * N + iy * NX + ix
        best[sid] = 0
        dx, dy = abs(ix - gx), abs(iy - gy)
        heapq.heappush(heap, (10 * max(dx, dy) + 4 * min(dx, dy), 0, sid, -1))
    two = len(layers) > 1
    while heap:
        f, gc, sid, pd = heapq.heappop(heap)
        if gc > best.get(sid, 1 << 60):
            continue
        if sid in targets:
            path = [sid]
            while sid in came:
                sid = came[sid]; path.append(sid)
            return path[::-1]
        L, cell = divmod(sid, N)
        iy, ix = divmod(cell, NX)
        cm = cost[L]; lc = lcost[L]
        for d, (dx, dy, sc) in enumerate(STEP):
            jx, jy = ix + dx, iy + dy
            if jx < x0 or jx > x1 or jy < y0 or jy > y1:
                continue
            c2 = jy * NX + jx
            mult = cm[c2]
            if not mult:
                continue
            if dx and dy and not (cm[iy * NX + jx] and cm[jy * NX + ix]):
                continue                                 # no diagonal corner cutting
            ng = gc + int(sc * mult * lc) + (TURN if d != pd and pd >= 0 else 0)
            s2 = L * N + c2
            if ng < best.get(s2, 1 << 60):
                best[s2] = ng; came[s2] = sid
                ax, ay = abs(jx - gx), abs(jy - gy)
                heapq.heappush(heap, (ng + 10 * max(ax, ay) + 4 * min(ax, ay), ng, s2, d))
        if two:
            L2 = 1 - L
            if cost[L2][cell]:
                if cell in free_change:
                    ng = gc + 1
                elif vok[cell]:
                    ng = gc + VIA_COST
                else:
                    ng = None
                if ng is not None:
                    s2 = L2 * N + cell
                    if ng < best.get(s2, 1 << 60):
                        best[s2] = ng; came[s2] = sid
                        ax, ay = abs(ix - gx), abs(iy - gy)
                        heapq.heappush(heap, (ng + 10 * max(ax, ay) + 4 * min(ax, ay), ng, s2, -1))
    return None

def fanout(nid, src, conn, wide=True, maxr=6.0):
    """Dijkstra on F from a pad to the nearest spot where a plane via fits (or an existing tie-in)."""
    cost, vok = passmaps(nid, wide)
    cm = cost[F]
    sx, sy = src
    m = int(maxr / G)
    x0, x1, y0, y1 = max(0, sx - m), min(NX - 1, sx + m), max(0, sy - m), min(NY - 1, sy + m)
    s0 = sy * NX + sx
    best, came, heap = {s0: 0}, {}, [(0, s0, -1)]
    NEWVIA = 60
    SINK = -1
    while heap:
        gc, cell, pd = heapq.heappop(heap)
        if cell == SINK:
            end = came[SINK]
            path = [end]
            while path[-1] in came and path[-1] != s0:
                path.append(came[path[-1]])
            return path[::-1], (end not in conn)
        if gc > best.get(cell, 1 << 60):
            continue
        iy, ix = divmod(cell, NX)
        if cell in conn:
            if gc < best.get(SINK, 1 << 60):
                best[SINK] = gc; came[SINK] = cell; heapq.heappush(heap, (gc, SINK, -1))
        elif vok[cell]:
            ng = gc + NEWVIA
            if ng < best.get(SINK, 1 << 60):
                best[SINK] = ng; came[SINK] = cell; heapq.heappush(heap, (ng, SINK, -1))
        for d, (dx, dy, sc) in enumerate(STEP):
            jx, jy = ix + dx, iy + dy
            if jx < x0 or jx > x1 or jy < y0 or jy > y1:
                continue
            c2 = jy * NX + jx
            mult = cm[c2]
            if not mult:
                continue
            if dx and dy and not (cm[iy * NX + jx] and cm[jy * NX + ix]):
                continue
            ng = gc + sc * (1 if mult == 1 else 2) + (TURN if d != pd and pd >= 0 else 0)
            if ng < best.get(c2, 1 << 60):
                best[c2] = ng; came[c2] = cell
                heapq.heappush(heap, (ng, c2, d))
    return None, False

def emit(path_states, nid, wide):
    """Turn a list of state ids into track segments (+ vias); returns the cells used."""
    pw = [((own_pwr[L] == 0) | (own_pwr[L] == nid)) for L in (F, BK)] if wide else None
    pts = []
    for sid in path_states:
        L, cell = divmod(sid, N); iy, ix = divmod(cell, NX)
        pts.append((L, ix, iy))
    newvias, segs = [], []
    i = 0
    while i < len(pts) - 1:
        L, ix, iy = pts[i]
        L2, jx, jy = pts[i + 1]
        if L2 != L:
            newvias.append((ix, iy)); i += 1
            continue
        d = (jx - ix, jy - iy)
        wd = W_PWR if (wide and pw[L][iy, ix] and pw[L][jy, jx]) else W_SIG
        k = i + 1
        while k < len(pts) - 1:
            a, b_ = pts[k], pts[k + 1]
            if b_[0] != L or (b_[1] - a[1], b_[2] - a[2]) != d:
                break
            w2 = W_PWR if (wide and pw[L][a[2], a[1]] and pw[L][b_[2], b_[1]]) else W_SIG
            if w2 != wd:
                break
            k += 1
        segs.append((L, ix, iy, pts[k][1], pts[k][2], wd))
        i = k
    return segs, newvias

# ---------------------------------------------------------------------------------------------
# netlist -> terminals
# ---------------------------------------------------------------------------------------------
def terminal(p):
    """(ix, iy, layers) of the routing start point of a pad."""
    if p["term"]:
        return p["term"][0], p["term"][1], (F,)
    ix, iy = node(p["x"], p["y"])
    return ix, iy, ((F, BK) if p["kind"] == "pth" else ((F,) if p["F"] else (BK,)))

nets = {}
for p in pads:
    if p["nid"] > 0 and not p["net"].startswith("unconnected-") and p["kind"] != "npth":
        nets.setdefault(p["net"], []).append(p)

failed = []
stats = dict(narrow_mm=0.0)

def commit(segs, newvias, nid):
    for (L, ax, ay, bx, by, wd) in segs:
        add_track(ax * G, ay * G, bx * G, by * G, wd, nid, L)
    for (ix, iy) in newvias:
        add_via(ix * G, iy * G, nid)

def pad_join(p, nid):
    """Tiny track from the true pad centre to its grid node (pads are rarely exactly on grid)."""
    if p["term"] or p["kind"] == "npth":
        return
    ix, iy = node(p["x"], p["y"])
    if abs(ix * G - p["x"]) > 1e-6 or abs(iy * G - p["y"]) > 1e-6:
        for L in ((F, BK) if p["kind"] == "pth" else (F,)):
            tracks.append(dict(net=nid, layer=LNAME[L], x1=round(p["x"], 4), y1=round(p["y"], 4), x2=round(ix * G, 4), y2=round(iy * G, 4), w=W_SIG))

def pad_cells(p):
    return {iy * NX + ix for ix in range(int(math.ceil((p["x0"] + 0.1) / G)), int(math.floor((p["x1"] - 0.1) / G)) + 1)
            for iy in range(int(math.ceil((p["y0"] + 0.1) / G)), int(math.floor((p["y1"] - 0.1) / G)) + 1)}

def route_plane_net(name, only_stubs=False):
    nid = netid[name]
    conn = connected[name]
    todo = [p for p in nets[name] if p["kind"] == "smd" and not p.get("ep") and not p.get("fanned")
            and (p["term"] or not only_stubs)]
    # fine-pitch IC pins first (least room), then by pad size
    todo.sort(key=lambda p: (0 if p["term"] else 1, (p["x1"] - p["x0"]) * (p["y1"] - p["y0"])))
    for attempt in range(3):                      # pads that found no via spot retry: a neighbour may offer a tie-in now
        left = []
        for p in todo:
            ix, iy, _ = terminal(p)
            path, need_via = fanout(nid, (ix, iy), conn)
            if path is None:
                path, need_via = fanout(nid, (ix, iy), conn, maxr=15.0)
            if path is None:
                left.append(p)
                continue
            segs, _ = emit([c for c in path], nid, True)          # states on F: sid == cell
            commit(segs, [], nid)
            pad_join(p, nid)
            if need_via:
                iy2, ix2 = divmod(path[-1], NX)
                add_via(ix2 * G, iy2 * G, nid)
            conn.update(path)
            conn.update(pad_cells(p))
            p["fanned"] = True
        todo = left
        if not todo:
            break
    if only_stubs:
        return
    for p in todo:
        failed.append(dict(net=name, x1=p["x"], y1=p["y"], x2=p["x"] + 1, y2=p["y"] + 1, why=f"no via spot for {p['ref']}.{p['num']}"))

def hpwl(ps):
    return (max(p["x"] for p in ps) - min(p["x"] for p in ps)) + (max(p["y"] for p in ps) - min(p["y"] for p in ps))

def route_tree_net(name):
    nid = netid[name]
    wide = is_power(name)
    ps = nets[name]
    if len(ps) < 2:
        return True
    terms = [terminal(p) for p in ps]
    free_change = {t[1] * NX + t[0] for t, p in zip(terms, ps) if p["kind"] == "pth"}
    # groups of terminals that are already joined (stacked pads, hand-made pre-routes)
    groups = []
    for (ix, iy, ls), p in zip(terms, ps):
        groups.append(dict(pads={(p["ref"], p["num"])}, states={(L, ix, iy) for L in ls}, names=[f"{p['ref']}.{p['num']}"]))
    for padset, extra in pre_groups.get(name, []):
        hit = [gr for gr in groups if gr["pads"] & padset]
        if not hit:
            continue
        keep = hit[0]
        for gr in hit[1:]:
            keep["pads"] |= gr["pads"]; keep["states"] |= gr["states"]; keep["names"] += gr["names"]
            groups.remove(gr)
        keep["states"] |= set(extra)
    merged = []                                    # identical start nodes (stacked pads) are one group
    for gr in groups:
        for m in merged:
            if m["states"] & gr["states"]:
                m["states"] |= gr["states"]; m["pads"] |= gr["pads"]; m["names"] += gr["names"]
                break
        else:
            merged.append(gr)
    groups = merged
    if len(groups) < 2:
        for p in ps:
            pad_join(p, nid)
        return True
    def centre(gr):
        return (sum(s[1] for s in gr["states"]) / len(gr["states"]), sum(s[2] for s in gr["states"]) / len(gr["states"]))
    cxm = sum(centre(gr)[0] for gr in groups) / len(groups); cym = sum(centre(gr)[1] for gr in groups) / len(groups)
    groups.sort(key=lambda gr: abs(centre(gr)[0] - cxm) + abs(centre(gr)[1] - cym))
    tree = set(); reps = []
    def add_group(gr):
        for (L, ix, iy) in gr["states"]:
            tree.add(L * N + iy * NX + ix)
            reps.append((ix, iy))
    add_group(groups[0])
    remaining = groups[1:]
    ok = True
    while remaining:
        def dist(gr):
            return min(max(abs(s[1] - rx), abs(s[2] - ry)) for s in gr["states"] for rx, ry in reps)
        gr = min(remaining, key=dist)
        remaining.remove(gr)
        src = sorted(gr["states"])
        ix, iy = src[0][1], src[0][2]
        goal = min(reps, key=lambda r: max(abs(ix - r[0]), abs(iy - r[1])))
        path = None
        fc = free_change | {c for c, n in via_at.items() if n == nid}
        for margin in (6.0, 20.0, None):
            path = astar(nid, src, tree, goal, wide, fc, margin=margin)
            if path:
                break
        if not path:
            why = f"{'+'.join(gr['names'])} src_owner={[int(own_sig[s[0]][s[2], s[1]]) for s in src]}/{nid}"
            failed.append(dict(net=name, x1=ix * G, y1=iy * G, x2=goal[0] * G, y2=goal[1] * G, why=why))
            ok = False
            add_group(gr)          # keep going so the rest of the net still gets routed
            continue
        segs, newvias = emit(path, nid, wide)
        newvias = [v for v in newvias if (v[1] * NX + v[0]) not in fc]
        commit(segs, newvias, nid)
        for sid in path:
            tree.add(sid)
        for (vx, vy) in newvias:
            tree.add(F * N + vy * NX + vx); tree.add(BK * N + vy * NX + vx)
        for k in range(0, len(path), 15):
            c = path[k] % N
            reps.append((c % NX, c // NX))
        add_group(gr)
        for (L, ax, ay, bx, by, wd) in segs:
            if wide and wd == W_SIG:
                stats["narrow_mm"] += math.hypot(bx - ax, by - ay) * G
    for p in ps:
        if (p["ref"], p["num"]) not in PRE_PADS:
            pad_join(p, nid)
    return ok

def main():
    t0 = time.time()
    first = sys.argv[1].split(",") if len(sys.argv) > 1 and sys.argv[1] else []
    first += [n for suf in getattr(PL, "ROUTE_FIRST", []) for n in nets if n.endswith(suf) and n not in first]
    tree_nets = [n for n in nets if n not in PLANES and len(nets[n]) >= 2]
    tree_nets.sort(key=lambda n: (0 if is_power(n) else 1, hpwl(nets[n])))
    local = [n for n in tree_nets if n in first or hpwl(nets[n]) < 6.0 or n.endswith(POWER_SUFFIX)]
    local.sort(key=lambda n: (first.index(n) if n in first else 999))
    rest = [n for n in tree_nets if n not in local]
    rest.sort(key=lambda n: (0 if n in first else 1, 0 if is_power(n) else 1, hpwl(nets[n])))
    import random
    seed = int(os.environ.get("SEED", "0"))
    if seed:                                     # perturb the order: different passes get stuck in different places
        rng = random.Random(seed)
        jit = {n: rng.uniform(0.5, 1.5) for n in tree_nets}
        rest.sort(key=lambda n: (0 if n in first else 1, hpwl(nets[n]) * jit[n]))
        loc2 = [n for n in local if n not in first]
        rng.shuffle(loc2)
        local = [n for n in local if n in first] + loc2
    pri = [n for n in local if n in first]
    for n in pri:
        route_tree_net(n)
    for n in ("GND", "+3V3"):                    # supply pins of fine-pitch ICs before signals box them in
        route_plane_net(n, only_stubs=True)
    for n in local:
        if n not in pri:
            route_tree_net(n)
    print(f"local nets: {len(local)} routed, {len(failed)} failed, {time.time() - t0:.0f}s", flush=True)
    for n in ("GND", "+3V3"):
        route_plane_net(n)
    print(f"plane fan-out done: {len(vias)} vias, {len(failed)} failed, {time.time() - t0:.0f}s", flush=True)
    for n in rest:
        t1 = time.time()
        ok = route_tree_net(n)
        print(f"  {n:45s} {len(nets[n]):2d} pads  {'ok' if ok else 'FAILED'}  {time.time() - t1:.1f}s", flush=True)
    names = {v: k for k, v in netid.items()}
    for t in tracks:
        t["net"] = names[t["net"]]
    for v in vias:
        v["net"] = names[v["net"]]
    json.dump(dict(tracks=tracks, vias=vias, failed=failed, failed_nets=sorted({f_["net"] for f_ in failed}), via_d=VIA_D, via_drill=VIA_DRILL), open(ROUTES, "w"))
    tl = sum(math.hypot(t["x2"] - t["x1"], t["y2"] - t["y1"]) for t in tracks)
    print(f"{len(tracks)} segments ({tl:.0f} mm), {len(vias)} vias, {len(failed)} FAILED connections, "
          f"{stats['narrow_mm']:.1f} mm of necked-down power track, {time.time() - t0:.0f}s")
    for f_ in failed:
        print("  FAILED", f_["net"], f_["why"])

if __name__ == "__main__":
    main()
