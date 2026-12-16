# Brain rev B: price check, 2026-12-14

Prices are from LCSC (USD), at the smallest price break that covers one board's quantity. They are not written into design.py.
DigiKey: not checked yet. Its Cloudflare bot check blocked the automated lookup.

## Parts as specified in design.py

| Ref | Qty | MPN | LCSC # | Stock | Unit | Line |
|---|---|---|---|---|---|---|
| U3 | 1 | STM32H723ZGT6 | C730146 | 31 | $12.99 | $12.99 |
| U8 | 1 | PCM3060PWR | C2651841 | 630 | $4.72 | $4.72 |
| U4 | 1 | APS6404L-3SQR-SN | C5333729 | 1,186 | $4.32 | $4.32 |
| U7 | 1 | IS25LP064A-JBLE (-TR) | C2841348 | 5,382 | $3.03 | $3.03 |
| U1 | 1 | AP7361C-33E-13 | C500795 | 2,280 | $1.22 | $1.22 |
| U2 | 1 | LP5907MFX-3.3/NOPB | C80670 | 27,750 | $0.164 (5+) | $0.16 |
| U6 | 1 | USBLC6-2SC6 (ST) | C7519 | 38,800 | $0.163 (5+) | $0.16 |
| J2 | 1 | TYPE-C-31-M-12 | — | yes | $0.189 | $0.19 |
| SW1, SW2 | 2 | TL3342F160QG | C2886898 | **2** | $0.58 | $1.17 |
| D2 | 1 | 150060GS75000 | **not on LCSC** | — | ~$0.15 est. | $0.15 |
| FB1 | 1 | BLM18KG601SN1D | C85833 | 1.4 M | $0.018 | $0.02 |
| D1 | 1 | SS14 (onsemi) | onsemi only in 3,000 reels | — | ~$0.05 est. (generic SS14) | $0.05 |
| Y1 | 1 | no MPN; X322516MLB4SI used as stand-in (check CL is 10 pF) | C13738 | 24,480 | $0.092 | $0.09 |
| 100 nF 0603 | 24 | C0603C104K5RACTU (KEMET) | C127833 | **0** | $0.082 (10+) | $1.98 |
| 10 µF 0805 | 9 | C2012X5R1V106K125AC (TDK) | C2168250 | **0** | $0.615 | $5.54 |
| 22 µF 0805 | 2 | C0805C226M8PACTU (KEMET) | C22442507 | **0** | $0.248 | $0.50 |
| 1 µF 0603 | 5 | GRM188R61E105KAADD | C3902541 | 10 | $0.057 (10+) | $0.29 |
| 4.7 µF 0805 | 2 | CL21A475KAQNNNE | C1779 | 233 k | $0.021 | $0.04 |
| 2.2 µF 0603 | 2 | CL10A225KO8NNNC | C23630 | 810 k | $0.008 | $0.02 |
| 12 pF 0603 | 2 | CL10C120JB8NNNC | C38523 | 22 k | $0.013 | $0.03 |
| Resistors 0603 | 17 | Yageo RC0603 / Panasonic ERJ-3EKF | e.g. C107701, C191124 | 68 k–900 k | $0.003–0.0075 | ~$0.10 |
| J1, J3 | 2 | pin headers (2 × 1×20 2.54 mm, 2×5 1.27 mm SMD) | no MPN, not checked | — | — | ~$1 est. |

**Total as specified: about $37.80** (≈ $36.80 checked + about $1 of headers, estimated).

## With common substitutes for the 3 out-of-stock capacitors

| Value | Substitute | LCSC # | Stock | Unit | Line |
|---|---|---|---|---|---|
| 100 nF 0603 ×24 | CL10B104KB8NNNC (50 V X7R) | C1591 | 527 k | $0.0056 (100+) | $0.13 |
| 10 µF 0805 ×9 | CL21A106KAYNNNE (25 V X5R) | C15850 | 1.4 M | $0.022 (20+) | $0.20 |
| 22 µF 0805 ×2 | CL21A226MQQNNNE (6.3 V X5R) | C5674 | 5.4 M | $0.021 (10+) | $0.04 |

**Total with substitutes: about $30.** Before using them, check the voltage ratings: 22 µF at 6.3 V is fine on +3V3 but not on the +5V input.

## Notes
- The MCU, codec, PSRAM and flash are about $25 of the total.
- TL3342F160QG: LCSC has only 2 in stock.
- Minimum order quantities (5+, 10+, 20+, 100+) push one-off spending above these per-board figures.
