#!/usr/bin/env python3
"""Show the Daisy's USB log and the ESP32's UART log side by side, with one clock.

    python dual_log.py [--daisy COM6] [--esp COM3] [--seconds 120] [--out both.log]
Ports default to "auto": the Daisy and a USB-serial adapter on J4 are found by their USB IDs.

Daisy: its micro-USB serial port (firmware built with PA_USB_LOG=1, the default).
ESP32: a 3.3 V USB-serial adapter on J4 (115200 baud). Leave either port out with "-".
Lines are prefixed with the PC time and DAISY / ESP32. ANSI colour codes from ESP-IDF are stripped.
"""
import argparse
import re
import sys
import threading
import time

import serial

# Port names differ per computer (COM8 on Windows, /dev/cu.usbmodem... on a Mac): "auto" picks the
# Daisy (STMicro USB ID) or a USB-serial adapter on J4 (FTDI, CP210x, CH340) by its USB vendor ID.
DAISY_VIDS, ADAPTER_VIDS = (0x0483,), (0x0403, 0x10C4, 0x1A86)


def find_port(name, vids, what):
    if name != 'auto':
        return name
    from serial.tools import list_ports
    found = [p.device for p in list_ports.comports() if p.vid in vids]
    if not found:
        raise SystemExit(f'no {what} found: plug it in, or give its port name instead of "auto"')
    return found[0]


ANSI = re.compile(rb"\x1b\[[0-9;]*m")
lock = threading.Lock()
t0 = time.time()


def reader(name, port, baud, stop, out):
    try:
        s = serial.Serial(port, baud, timeout=0.2)
        s.dtr = s.rts = False   # never pull the ESP32's EN/IO0 (J4 doesn't wire them, but be safe)
    except serial.SerialException as e:
        emit(out, name, f"[cannot open {port}: {e}]")
        return
    buf = b""
    while not stop.is_set():
        try:
            buf += s.read(1024)
        except serial.SerialException as e:
            emit(out, name, f"[{port} lost: {e}]")
            return
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            line = ANSI.sub(b"", line).rstrip(b"\r")
            if line:
                emit(out, name, line.decode("utf-8", "replace"))
    s.close()


def emit(out, name, text):
    with lock:
        msg = f"{time.time() - t0:8.3f}  {name:<5}  {text}"
        print(msg, flush=True)
        if out:
            out.write(msg + "\n")
            out.flush()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--daisy", default="auto")
    ap.add_argument("--esp", default="auto")
    ap.add_argument("--seconds", type=float, default=120)
    ap.add_argument("--out")
    a = ap.parse_args()
    out = open(a.out, "w", encoding="utf-8") if a.out else None
    stop = threading.Event()
    threads = []
    for name, port, baud, vids in (("DAISY", a.daisy, 115200, DAISY_VIDS), ("ESP32", a.esp, 115200, ADAPTER_VIDS)):
        if port == "auto":   # with auto, show whichever of the two is plugged in
            try:
                port = find_port(port, vids, name)
            except SystemExit as e:
                print(f"{name}: {e}")
                continue
        if port != "-":
            th = threading.Thread(target=reader, args=(name, port, baud, stop, out), daemon=True)
            th.start()
            threads.append(th)
    try:
        time.sleep(a.seconds)
    except KeyboardInterrupt:
        pass
    stop.set()
    for th in threads:
        th.join(1)
    if out:
        out.close()


if __name__ == "__main__":
    sys.exit(main())
