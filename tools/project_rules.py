"""Design rules + net classes written into guitar_amp.kicad_pro (pure JSON, any python)."""
import json, os
PRO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "kicad", "amp_board", "rev_a", "guitar_amp.kicad_pro"))
CLEARANCE, TRACK, TRACK_PWR, VIA_D, VIA_DRILL, EDGE = 0.15, 0.2, 0.5, 0.6, 0.3, 0.3
POWER_NETS = ["GND", "VBUS", "+5V", "+5VA", "+3V3", "*+3V3_HP"]
MIN_VIA_D, MIN_VIA_RING = 0.5, 0.1        # hand-placed stitching vias are 0.5 / 0.3 mm (fine for JLCPCB 4-layer)
RULES = {"min_clearance": CLEARANCE, "min_track_width": 0.15, "min_via_diameter": MIN_VIA_D, "min_through_hole_diameter": VIA_DRILL,
         "min_via_annular_width": MIN_VIA_RING, "min_copper_edge_clearance": EDGE, "min_hole_clearance": 0.25, "min_hole_to_hole": 0.25,
         "min_connection": 0.0, "min_silk_clearance": 0.0, "min_text_height": 0.7, "min_text_thickness": 0.1,
         "solder_mask_to_copper_clearance": 0.0,
         "min_resolved_spokes": 1}        # pads tied to a plane by one spoke are also tied through other layers

def apply(pro=PRO):
    d = json.load(open(pro)) if os.path.exists(pro) else {"meta": {"filename": os.path.basename(pro), "version": 3}}
    ds = d.setdefault("board", {}).setdefault("design_settings", {})
    ds.setdefault("rules", {}).update(RULES)
    ds["track_widths"] = [0.0, TRACK, 0.3, TRACK_PWR]
    ds["via_dimensions"] = [{"diameter": 0.0, "drill": 0.0}, {"diameter": VIA_D, "drill": VIA_DRILL}]
    sev = ds.setdefault("rule_severities", {})
    sev["lib_footprint_mismatch"] = "ignore"     # footprints are stock; only reference text size/position differ
    for k in ("silk_over_copper", "silk_overlap", "silk_edge_clearance"):
        sev[k] = "ignore"                        # dense board: the fab clips silkscreen at pads and at the edge
    ns = d.setdefault("net_settings", {})
    base = {"bus_width": 12, "clearance": CLEARANCE, "diff_pair_gap": 0.2, "diff_pair_via_gap": 0.25, "diff_pair_width": TRACK,
            "line_style": 0, "microvia_diameter": 0.3, "microvia_drill": 0.1, "pcb_color": "rgba(0, 0, 0, 0.000)",
            "priority": 2147483647, "schematic_color": "rgba(0, 0, 0, 0.000)", "track_width": TRACK, "tuning_profile": "",
            "via_diameter": VIA_D, "via_drill": VIA_DRILL, "wire_width": 6}
    ns["classes"] = [dict(base, name="Default"), dict(base, name="Power", track_width=TRACK_PWR, priority=0)]
    ns["netclass_patterns"] = [{"netclass": "Power", "pattern": p} for p in POWER_NETS]
    json.dump(d, open(pro, "w"), indent=2)

if __name__ == "__main__":
    apply(); print("rules written to", PRO)
