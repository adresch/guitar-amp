"""Board outline and component placement (board-relative mm, origin = top-left corner, y down).
Rotation is KiCad's (degrees, counter-clockwise on screen).

Floor plan (98 x 62 mm, top view):
  left edge    J5 guitar jack, analog front end above/right of it (far from the switchers)
  top edge     J7 line out, J4 microSD;  top-right: J6 phones on the right edge, U7 headphone amp
  middle       A1 Daisy Seed on sockets, USB end to the right; 3V3 and 5V converters underneath it
  bottom-left  RV1 volume, D3 status LED, SW2/SW3 preset buttons
  bottom edge  U8 ESP32 (antenna overhangs the edge), J8 prog header, SW4/SW5, SW1 power, J1 battery
  right edge   J2 USB-C with charger / ESD / port controller next to it
"""
W, H = 98.0, 62.0
ORIGIN = (60.0, 50.0)          # where the board's top-left corner sits on the KiCad sheet
HOLES = [(3.5, 3.5), (94.5, 3.5), (3.5, 58.5), (94.5, 58.5)]
KEEPOUTS = []                  # [layer or "all", x0, y0, x1, y1] extra router keep-outs

J7X, J6Y = 58.0, 13.5          # 3.5 mm jacks need a 4.4 x 1.4 mm notch in the board edge


def outline():
    return [[0, 0], [J7X - 2.2, 0], [J7X - 2.2, 1.4], [J7X + 2.2, 1.4], [J7X + 2.2, 0], [W, 0],
            [W, J6Y - 2.2], [W - 1.4, J6Y - 2.2], [W - 1.4, J6Y + 2.2], [W, J6Y + 2.2], [W, H], [0, H]]


PLACE = {
    # ---- Daisy Seed: pin 1 top-right, pins 1-20 along the top row, 21-40 along the bottom row
    "A1": (94.0, 23.5, 270),

    # ---- guitar input + buffer (top-left)
    "J5": (3.91, 22.0, 0),
    "R28": (9.5, 18.4, 0), "C23": (9.5, 16.7, 0), "C24": (13.6, 18.2, 0), "R29": (14.5, 15.9, 0),
    "D4": (18.3, 17.5, 180), "R30": (22.5, 17.5, 0),
    "U6": (29.0, 16.0, 0), "R31": (24.2, 14.7, 270), "R32": (22.3, 14.7, 270),
    "C27": (34.4, 14.1, 0), "R33": (34.4, 16.0, 0), "R34": (34.4, 17.9, 0), "C26": (38.6, 17.3, 0),
    "C14": (34.8, 12.5, 0), "FB1": (38.4, 12.5, 180), "C13": (38.6, 14.6, 0),
    "C29": (28.5, 10.6, 0), "R36": (32.9, 10.6, 0), "R35": (32.9, 8.8, 0),
    "TP7": (42.5, 13.5, 0), "TP8": (25.2, 10.8, 0), "TP9": (42.5, 17.0, 0),

    # ---- line out (top edge)
    "J7": (J7X, 4.5, 180),
    "C38": (49.5, 16.5, 0), "C37": (49.5, 19.2, 0), "R42": (53.5, 16.5, 0), "R41": (53.5, 19.2, 0),
    "R44": (56.8, 16.5, 0), "R43": (56.8, 19.2, 0),

    # ---- headphone amp + phones jack (top-right)
    "U7": (70.0, 17.9, 0), "C30": (65.6, 16.9, 0), "C31": (65.6, 18.9, 0), "C35": (72.3, 14.3, 0),
    "C32": (74.4, 18.15, 270), "C34": (75.5, 15.8, 0), "C33": (72.9, 20.9, 0), "R37": (66.4, 21.0, 0),
    "J6": (93.5, J6Y, 90), "R38": (83.0, 9.5, 0), "R39": (83.0, 11.3, 0), "R40": (83.0, 13.1, 0),

    # ---- microSD (top edge)
    "J4": (73.5, 6.7, 180),
    "R15": (77.0, 19.5, 90), "R16": (78.7, 19.5, 90), "R17": (80.4, 19.5, 90), "R18": (82.1, 19.5, 90),
    "R19": (83.8, 19.5, 90), "C19": (83.3, 15.9, 0), "C20": (78.6, 16.0, 0),

    # ---- controls (bottom-left)
    "RV1": (6.0, 46.0, 0), "C21": (21.5, 54.5, 0),
    "D3": (21.1, 45.5, 0), "R25": (20.6, 51.0, 90), "R26": (22.3, 51.0, 90), "R27": (24.0, 51.0, 90),
    "SW2": (29.5, 44.2, 0), "SW3": (29.5, 53.0, 0),

    # ---- ESP32 (bottom edge, antenna hangs over the edge)
    "U8": (47.5, 55.69, 180),
    "J8": (59.6, 42.3, 0), "C40": (59.4, 55.4, 0), "C41": (59.4, 57.6, 0), "C42": (59.3, 59.6, 0),
    "SW4": (66.2, 43.5, 0), "SW5": (66.2, 49.7, 0),
    "R45": (73.2, 53.5, 0), "R46": (73.2, 55.2, 0), "C39": (76.6, 55.2, 0),

    # ---- under the Daisy: 3V3 buck-boost, 5 V boost, small digital passives
    "U2": (66.0, 31.0, 0), "L1": (61.0, 31.0, 90), "C6": (65.6, 26.5, 0), "C7": (69.4, 26.5, 0),
    "C8": (69.9, 28.4, 0), "C5": (66.0, 35.0, 0), "R10": (70.3, 32.7, 0),
    "U3": (84.0, 31.6, 0), "L2": (77.6, 33.0, 0), "C10": (83.3, 26.9, 90), "C11": (78.8, 26.5, 180),
    "C12": (86.6, 26.4, 0), "C9": (84.6, 35.5, 180), "C22": (91.3, 35.6, 0),
    "R23": (73.9, 27.0, 90), "R24": (72.25, 27.0, 90), "C43": (73.9, 30.3, 90), "C44": (72.25, 30.3, 90),
    "R20": (55.5, 26.4, 0), "R21": (55.5, 28.2, 0), "R22": (90.6, 26.4, 0),
    "R11": (49.0, 35.8, 0), "C15": (52.4, 35.8, 0), "R12": (52.4, 34.0, 0),
    "J3": (85.2, 53.7, 90),
    "TP1": (57.2, 35.8, 0), "TP5": (57.2, 33.1, 0), "TP4": (70.5, 35.3, 0), "TP6": (87.95, 35.5, 0),
    "TP3": (46.6, 33.6, 0), "R8": (61.1, 35.6, 0),

    # ---- charger, battery, power switch (bottom-right)
    "U1": (77.1, 47.5, 0), "C4": (72.3, 48.0, 180), "R1": (72.5, 45.5, 180),
    "C1": (80.3, 42.4, 90), "R2": (75.2, 42.4, 90), "R4": (78.6, 42.4, 90), "R5": (76.9, 42.4, 90),
    "C2": (82.0, 47.5, 0), "C3": (82.0, 49.7, 0), "R3": (81.2, 45.4, 0),
    "Q1": (76.9, 52.3, 90), "R6": (63.45, 35.3, 90), "R7": (72.4, 50.3, 0),
    "D1": (80.4, 51.6, 0), "R9": (80.4, 53.2, 0),
    "J1": (64.2, 55.2, 0), "Q2": (70.9, 59.5, 90), "SW1": (77.5, 59.8, 0),
    "TP2": (82.0, 55.5, 0),

    # ---- USB-C (right edge); the area in front of the connector pads is kept free for the escape
    "J2": (95.0, 48.0, 90), "U4": (86.0, 48.0, 0),
    "U5": (87.2, 43.6, 180), "C17": (83.5, 43.0, 0), "C18": (90.7, 41.6, 0),
    "R13": (88.3, 56.6, 0), "R14": (85.0, 56.6, 0),
    "D2": (86.9, 60.0, 0), "C16": (85.4, 50.9, 0),
}

# Hand-made escape for the USB-C data pins.  The receptacle interleaves D+ / D- / D+ / D- (B6 A7 A6 B7), so one
# pad of each pair has to change layer.  The outer pads (B6, B7) run straight through the ESD array U4 on top;
# the inner pads (A7, A6) drop to the bottom layer through two staggered vias.  (layer, x, y) points, 0.2 mm wide.
PREROUTES = [
    dict(net="USB_DP", pads=[("J2", "B6"), ("U4", "6"), ("U4", "1")], pts=[("F", 90.96, 47.25), ("F", 84.86, 47.25)]),
    dict(net="USB_DM", pads=[("J2", "B7"), ("U4", "4"), ("U4", "3")], pts=[("F", 90.96, 48.75), ("F", 84.86, 48.75)]),
    dict(net="USB_DM", pads=[("J2", "A7")], pts=[("F", 90.96, 47.75), ("F", 89.3, 47.8)], via=True),
    dict(net="USB_DP", pads=[("J2", "A6")], pts=[("F", 90.96, 48.25), ("F", 89.95, 48.25), ("F", 89.8, 48.4), ("F", 88.7, 48.4),
                                                ("F", 88.5, 48.2)], via=True),
    dict(net="VBUS", pads=[("U4", "5")], pts=[("F", 87.14, 48.0), ("F", 86.2, 48.0)], via=True),
    dict(net="GND", pads=[("U4", "2")], pts=[("F", 84.86, 48.0), ("F", 83.0, 48.0)]),      # into C2's ground pad
]

# Nets routed before everything else (matched by name ending): escapes that are easily boxed in by wide power tracks.
ROUTE_FIRST = ["/SBU1", "/SBU2", "/CC2", "/CC1", "VBUS", "/PWR_EN", "I2C_SCL", "I2C_SDA", "USB_INT_N", "CHG_HI",
               "PGOOD_N", "/EN1", "ESP_IO0", "ESP_EN"]

# Silkscreen labels: (text, x, y, size mm, rotation)
LABELS = [
    ("POCKET GUITAR AMP  Rev A", 24.0, 3.2, 1.5, 0),
    ("GUITAR IN", 10.5, 42.3, 1.0, 0),
    ("+", 64.2, 53.0, 1.2, 0), ("-", 66.2, 53.0, 1.2, 0),
]
LABELS_BACK = [
    ("POCKET GUITAR AMP  Rev A", 30.0, 5.0, 1.5, 0),
    ("BATT: + is the pin nearest the ESP32", 62.0, 58.0, 1.0, 0),
    ("LINE OUT", 58.0, 9.5, 1.0, 0), ("microSD", 73.5, 6.0, 1.0, 0), ("PHONES", 90.0, 13.5, 1.0, 90),
    ("USB-C", 91.5, 48.0, 1.0, 90), ("POWER", 77.5, 57.5, 1.0, 0), ("GUITAR IN", 12.0, 30.0, 1.0, 0),
    ("VOL", 12.0, 49.0, 1.0, 0), ("ESP PROG: GND TX RX EN IO0", 55.5, 47.5, 0.8, 90),
]
