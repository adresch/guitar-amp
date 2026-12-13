#!/usr/bin/env bash
# Flash the Daisy and/or the ESP32 without pressing any buttons.
#
# Needs a Daisy already running firmware with the USB serial commands (main.cpp: dfu / esp-boot /
# esp-run), the Daisy's micro-USB plugged in, and for the ESP32 the USB-serial adapter on J4.
#
#   firmware/tools/remote_flash.sh daisy COM8
#   firmware/tools/remote_flash.sh esp   COM8 COM3
#   firmware/tools/remote_flash.sh both  COM8 COM3     (ESP32 first: it needs the Daisy running)
#
# Run from Git Bash with the Arm toolchain, make and dfu-util on PATH (see docs/daisy-firmware.md).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
fw="$(cd "$here/.." && pwd)"
PY="${PY:-/c/Espressif/tools/python/v6.1.1/venv/Scripts/python.exe}"
what="${1:?daisy|esp|both}"; daisy_port="${2:?Daisy USB serial port, e.g. COM8}"; esp_port="${3:-COM3}"

send() {   # send one command line to the Daisy and echo what it answers for a moment
    "$PY" -I - "$daisy_port" "$1" <<'EOF'
import sys, time, serial
s = serial.Serial(sys.argv[1], 115200, timeout=0.2)
s.reset_input_buffer()
s.write((sys.argv[2] + "\n").encode())
end = time.time() + 1.0
while time.time() < end:
    for line in s.read(4096).decode(errors="replace").splitlines():
        if line.startswith("cmd:") or " cmd:" in line: print("  daisy:", line.strip())
try: s.close()
except Exception: pass
EOF
}

flash_esp() {
    echo "== ESP32: download mode via the Daisy"
    send esp-boot
    (cd "$fw/esp32/build" && "$PY" -m esptool --chip esp32 -p "$esp_port" -b 460800 \
        --before no-reset --after no-reset write-flash @flash_args)
    send esp-run
}

flash_daisy() {
    echo "== Daisy: reboot into its bootloader"
    send dfu || true          # the port vanishes as the Daisy reboots
    for _ in $(seq 40); do
        dfu-util -l 2>/dev/null | grep -q "0x90000000" && break
        sleep 0.5
    done
    # The bootloader sometimes lists itself before it accepts a download: retry a few times.
    for attempt in 1 2 3; do
        (cd "$fw/daisy" && make program-dfu) && return 0
        echo "== DFU download failed (attempt $attempt), retrying"
        sleep 2
    done
    return 1
}

case "$what" in
    daisy) flash_daisy ;;
    esp)   flash_esp ;;
    both)  flash_esp; flash_daisy ;;
    *) echo "usage: $0 daisy|esp|both DAISY_PORT [ESP_PORT]"; exit 2 ;;
esac
echo "== done"
