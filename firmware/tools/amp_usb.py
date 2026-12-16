#!/usr/bin/env python3
"""Talk to the amp over the Daisy's USB serial port (docs/protocol.md frames between 0x00 bytes).

  amp_usb.py ir-convert cab.wav cab.pair         WAV -> amp IR file (48 kHz mono, 2048 samples)
  amp_usb.py ir-upload COM8 cab.wav [--slot N]   convert, upload, and (optionally) select it in
                                                 the Cab block in slot N (1-8) of the edit buffer
  amp_usb.py capture-upload COM8 amp.namb [--slot N]
                                                 upload a NAM A2-Lite capture (.namb, as TONE3000's
                                                 nam2namb or the app writes it) and (optionally)
                                                 select it in the Capture block in slot N (1-8)
  amp_usb.py files COM8                          list the files on the amp
  amp_usb.py delete COM8 ID                      delete a file (ID in hex, as listed)
  amp_usb.py esp-flash COM8 pocket_amp_esp32.bin update the ESP32 firmware through the Daisy
                                                 (needs Daisy firmware with the pass-through and a
                                                 running ESP32 firmware; J4 is still the way to
                                                 flash a blank or broken ESP32)
  amp_usb.py daisy-flash COM8 pocket_amp.bin     update the Daisy firmware over its USB serial port, as
                                                 the app does (no DFU button needed; needs Daisy
                                                 firmware 0.3 or later already running)

PORT is the Daisy's serial port (COM8, /dev/cu.usbmodem...), or "auto" to find it.
Needs pyserial: `pip install pyserial`, or run it with ESP-IDF's Python, which has it
(~/.espressif/python_env/idf6.1_py3.12_env/bin/python). The amp keeps printing its log on the same
port; it is shown with -v.
"""
import argparse
import hashlib
import math
import struct
import sys
import time
import zlib

IR_FRAMES = 2048
IR_RATE = 48000

# ---------------------------------------------------------------- WAV -> PAIR

def read_wav(path):
    """Returns (rate, first channel as a list of floats). PCM 16/24/32-bit and float 32/64."""
    data = open(path, 'rb').read()
    if data[:4] != b'RIFF' or data[8:12] != b'WAVE':
        raise ValueError('not a WAV file')
    pos, fmt, raw = 12, None, None
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack_from('<I', data, pos + 4)[0]
        body = data[pos + 8:pos + 8 + size]
        if cid == b'fmt ':
            fmt = body
        elif cid == b'data':
            raw = body
        pos += 8 + size + (size & 1)
    if fmt is None or raw is None:
        raise ValueError('WAV without fmt or data chunk')
    tag, ch, rate = struct.unpack_from('<HHI', fmt, 0)
    bits = struct.unpack_from('<H', fmt, 14)[0]
    if tag == 0xFFFE and len(fmt) >= 26:
        tag = struct.unpack_from('<H', fmt, 24)[0]   # WAVE_FORMAT_EXTENSIBLE sub-format
    width = bits // 8
    step = width * ch
    n = len(raw) // step
    out = []
    for i in range(n):
        b = raw[i * step:i * step + width]
        if tag == 3 and width == 4:
            v = struct.unpack('<f', b)[0]
        elif tag == 3 and width == 8:
            v = struct.unpack('<d', b)[0]
        elif tag == 1 and width == 2:
            v = struct.unpack('<h', b)[0] / 32768.0
        elif tag == 1 and width == 3:
            v = int.from_bytes(b, 'little', signed=True) / 8388608.0
        elif tag == 1 and width == 4:
            v = struct.unpack('<i', b)[0] / 2147483648.0
        elif tag == 1 and width == 1:
            v = (b[0] - 128) / 128.0
        else:
            raise ValueError(f'unsupported WAV format (tag {tag}, {bits} bits)')
        out.append(v)
    return rate, out


def resample(x, src, dst, n_out):
    """Windowed-sinc resampling (Blackman, 32 zero crossings), first n_out output samples."""
    if src == dst:
        return (x + [0.0] * n_out)[:n_out]
    ratio = dst / src
    cutoff = min(1.0, ratio)          # low-pass at the lower Nyquist
    half = 32
    out = []
    for j in range(n_out):
        t = j / ratio                  # position in source samples
        lo, hi = int(math.floor(t - half / cutoff)), int(math.ceil(t + half / cutoff))
        acc = 0.0
        for i in range(max(lo, 0), min(hi, len(x) - 1) + 1):
            u = (t - i) * cutoff
            if abs(u) >= half:
                continue
            s = 1.0 if u == 0 else math.sin(math.pi * u) / (math.pi * u)
            w = 0.42 + 0.5 * math.cos(math.pi * u / half) + 0.08 * math.cos(2 * math.pi * u / half)
            acc += x[i] * s * w * cutoff
        out.append(acc)
    return out


def make_pair(samples):
    """PAIR v1 file bytes (see firmware/daisy/core/ir.h). Trailing near-silence is trimmed."""
    s = list(samples[:IR_FRAMES])
    peak = max((abs(v) for v in s), default=0.0)
    if peak <= 0:
        raise ValueError('the IR is silent')
    end = len(s)
    while end > 64 and abs(s[end - 1]) < peak * 1e-4:
        end -= 1
    s = s[:end]
    return struct.pack('<IHHII', 0x52494150, 1, 1, IR_RATE, len(s)) + struct.pack(f'<{len(s)}f', *s)


def wav_to_pair(path):
    rate, x = read_wav(path)
    return make_pair(resample(x, rate, IR_RATE, IR_FRAMES))


def file_id(data):
    fid = zlib.crc32(data) & 0xFFFFFF
    return fid or 1

# ---------------------------------------------------------------- protocol over USB serial

FILE_LIST, FILE_LIST_RESP, FILE_BEGIN, FILE_CHUNK, FILE_END, FILE_DELETE, FILE_ADDED = range(0x70, 0x77)
SET_PARAM, ACK = 0x30, 0x7F
HELLO, HELLO_RESP = 0x01, 0x02
FW_BEGIN, FW_CHUNK, FW_END, FW_PROGRESS = 0x80, 0x81, 0x82, 0x83
BT_GET_INFO, BT_INFO, ESP_FW_BEGIN, ESP_FW_CHUNK, ESP_FW_END = 0xE0, 0xE1, 0xE4, 0xE5, 0xE6
OTA_ACK_EVERY = 8   # the ESP32 ACKs the chunk ending each window of 8 (pa_bridge.h PA_OTA_ACK_EVERY)
STATUS = {0: 'OK', 1: 'BAD_FRAME', 2: 'UNKNOWN_TYPE', 3: 'BAD_ARG', 4: 'BUSY', 5: 'NOT_FOUND',
          6: 'CPU_LIMIT', 7: 'STORAGE_FULL', 8: 'STORAGE', 9: 'CRC_MISMATCH', 10: 'WRONG_STATE',
          11: 'VERSION_MISMATCH'}


def crc16(b):
    crc = 0xFFFF
    for x in b:
        crc ^= x << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def cobs_encode(b):
    out, code_i, code = bytearray([0]), 0, 1
    for x in b:
        if x == 0:
            out[code_i] = code
            code_i, code = len(out), 1
            out.append(0)
        else:
            out.append(x)
            code += 1
            if code == 0xFF:
                out[code_i] = code
                code_i, code = len(out), 1
                out.append(0)
    out[code_i] = code
    out.append(0)
    return bytes(out)


def cobs_decode(b):
    out, i = bytearray(), 0
    while i < len(b):
        code = b[i]
        if code == 0 or i + code > len(b):
            return None
        out += b[i + 1:i + code]
        i += code
        if code < 0xFF and i < len(b):
            out.append(0)
    return bytes(out)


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


class Amp:
    def __init__(self, port, verbose=False):
        try:
            import serial
        except ImportError:
            raise SystemExit('pyserial is missing: pip install pyserial, or run this with ESP-IDF\'s Python '
                             '(~/.espressif/python_env/idf6.1_py3.12_env/bin/python)')
        port = find_port(port, DAISY_VIDS, 'Daisy')
        self.s = serial.Serial(port, 115200, timeout=0.05)
        self.verbose = verbose
        self.buf, self.in_frame, self.text = bytearray(), False, bytearray()
        self.frames, self.seq = [], 0
        self.retries = 0

    def close(self):
        self.s.close()

    def _pump(self):
        for c in self.s.read(4096):
            if c == 0:
                if self.in_frame and self.buf:
                    f = cobs_decode(bytes(self.buf))
                    if f and len(f) >= 6 and crc16(f[:-2]) == f[-2] | (f[-1] << 8):
                        self.frames.append((f[0], f[1], f[4:-2]))
                self.buf.clear()
                self.in_frame = not self.in_frame
            elif self.in_frame:
                self.buf.append(c)
            else:
                if c in (10, 13):
                    if self.text and self.verbose:
                        print('  amp:', self.text.decode(errors='replace'))
                    self.text.clear()
                else:
                    self.text.append(c)

    def send(self, typ, payload=b''):
        self.seq = self.seq % 255 + 1
        f = bytes([typ, self.seq, len(payload) & 0xFF, len(payload) >> 8]) + payload
        f += struct.pack('<H', crc16(f))
        self.s.write(b'\x00' + cobs_encode(f))
        return self.seq

    def wait(self, seq, timeout=3.0, types=None):
        end = time.time() + timeout
        while time.time() < end:
            self._pump()
            for i, (t, sq, p) in enumerate(self.frames):
                if sq == seq and (types is None or t in types):
                    del self.frames[i]
                    return t, p
        return None, None

    def ack(self, seq, timeout=3.0):
        t, p = self.wait(seq, timeout, (ACK,))
        if t is None:
            return None, 0
        st, detail = struct.unpack('<BH', p[:3])
        return st, detail

    def request(self, typ, payload=b'', timeout=3.0, retries=2):
        for _ in range(retries + 1):
            seq = self.send(typ, payload)
            st, detail = self.ack(seq, timeout)
            if st is not None:
                return st, detail
        raise TimeoutError(f'no answer to request 0x{typ:02x}')

    def list_files(self, kind=0):
        out, first = [], 0
        while True:
            for _ in range(3):
                seq = self.send(FILE_LIST, struct.pack('<BH', kind, first))
                t, p = self.wait(seq, 2.0)
                if t is not None:
                    break
            if t == ACK:
                raise RuntimeError('FILE_LIST: ' + STATUS.get(p[0], str(p[0])))
            if t is None:
                raise TimeoutError('no answer to FILE_LIST')
            _, total, _, count = struct.unpack_from('<BHHB', p, 0)
            for i in range(count):
                fid, size = struct.unpack_from('<II', p, 6 + 40 * i)
                name = p[14 + 40 * i:46 + 40 * i].split(b'\0')[0].decode(errors='replace')
                out.append((fid, size, name))
            first += count
            if count == 0 or first >= total:
                return out

    def upload(self, kind, name, data):
        nm = name.encode()[:31].ljust(32, b'\0')
        st, chunk = self.request(FILE_BEGIN, struct.pack('<BII', kind, len(data), zlib.crc32(data)) + nm)
        if st != 0:
            raise RuntimeError('FILE_BEGIN: ' + STATUS.get(st, str(st)))
        offsets = list(range(0, len(data), chunk))
        t0 = time.time()
        for w in range(0, len(offsets), 8):
            window = offsets[w:w + 8]
            for attempt in range(4):
                seqs = [self.send(FILE_CHUNK, struct.pack('<I', o) + data[o:o + chunk]) for o in window]
                # The amp ACKs the chunk ending each 8-chunk window and the file's last chunk.
                st, _ = self.ack(seqs[-1], 3.0)
                if st == 0:
                    break
                if st is not None:
                    raise RuntimeError('FILE_CHUNK: ' + STATUS.get(st, str(st)))
            else:
                raise TimeoutError('chunks not acknowledged')
            print(f'\r  {min(len(data), (w + 8) * chunk)}/{len(data)} bytes', end='', flush=True)
        st, _ = self.request(FILE_END, timeout=5.0)
        print(f'  ({time.time() - t0:.1f} s)')
        if st != 0:
            raise RuntimeError('FILE_END: ' + STATUS.get(st, str(st)))
        return file_id(data)

    def esp_info(self, timeout=2.0):
        """(name, firmware version) of the ESP32, asked through the Daisy, or None."""
        seq = self.send(BT_GET_INFO)
        t, p = self.wait(seq, timeout, (BT_INFO,))
        if t is None or len(p) < 30:
            return None
        return p[:24].split(b'\0')[0].decode(errors='replace'), '.'.join(str(v) for v in p[27:30])

    def esp_flash(self, image, chunk=512):
        """ESP32 OTA update over the Daisy's pass-through (docs/protocol.md 4.10)."""
        # BEGIN erases the ESP32's update slot first, which takes several seconds: no retry, it would restart.
        st, maxchunk = self.request(ESP_FW_BEGIN, struct.pack('<I', len(image)) + hashlib.sha256(image).digest(),
                                    timeout=30.0, retries=0)
        if st != 0:
            raise RuntimeError('ESP_FW_BEGIN: ' + STATUS.get(st, str(st)))
        chunk = min(chunk, maxchunk or chunk)   # 512 B: an 8-chunk window fits the Daisy's and ESP32's buffers
        offsets = list(range(0, len(image), chunk))
        t0 = time.time()
        for w in range(0, len(offsets), OTA_ACK_EVERY):
            window = offsets[w:w + OTA_ACK_EVERY]
            for attempt in range(6):
                seqs = [self.send(ESP_FW_CHUNK, struct.pack('<I', o) + image[o:o + chunk]) for o in window]
                # The ESP32 ACKs the chunk ending each window and the image's last chunk, and refuses
                # (WRONG_STATE) chunks after one that got lost: then the window goes again. A chunk
                # it already has is accepted again. ESP32 firmware before this fix aborted instead.
                st, _ = self.ack(seqs[-1], 3.0)
                if st == 0:
                    break
                if st is None and attempt >= 1 and w + OTA_ACK_EVERY >= len(offsets):
                    break   # ESP32 firmware before the fix never ACKs the last partial window: END checks it
                if st is not None and st != 10:
                    raise RuntimeError('ESP_FW_CHUNK: ' + STATUS.get(st, str(st)) + ' (start again)')
                self.retries += 1
            else:
                raise TimeoutError('chunks not acknowledged (an ESP32 firmware older than the resend fix '
                                   'gives up after a lost chunk: run the command again)')
            done = min(len(image), (w + OTA_ACK_EVERY) * chunk)
            print(f'\r  {done}/{len(image)} bytes  {100 * done // len(image)} %', end='', flush=True)
        st, _ = self.request(ESP_FW_END, timeout=20.0, retries=0)   # the ESP32 checks the SHA-256 first
        print(f'  ({time.time() - t0:.1f} s, {self.retries} window(s) resent)')
        if st != 0:
            raise RuntimeError('ESP_FW_END: ' + STATUS.get(st, str(st)))

    def daisy_version(self, timeout=1.0):
        """Daisy firmware version "x.y.z" from HELLO, or None."""
        seq = self.send(HELLO, bytes([1, 0]))
        t, p = self.wait(seq, timeout, (HELLO_RESP,))
        return '.'.join(str(v) for v in p[2:5]) if t is not None else None

    def daisy_flash(self, image, chunk=512):
        """Daisy firmware update (docs/protocol.md 4.9): stage, verify, install, reboot."""
        st, maxchunk = self.request(FW_BEGIN, bytes([1]) + struct.pack('<I', len(image)) + hashlib.sha256(image).digest())
        if st != 0:
            raise RuntimeError('FW_BEGIN: ' + STATUS.get(st, str(st)))
        chunk = min(chunk, maxchunk or chunk)
        offsets = list(range(0, len(image), chunk))
        t0 = time.time()
        for w in range(0, len(offsets), 8):
            window = offsets[w:w + 8]
            for attempt in range(4):
                seqs = [self.send(FW_CHUNK, struct.pack('<I', o) + image[o:o + chunk]) for o in window]
                # ACKed: the chunk ending each 8-chunk window, the image's last chunk. A resent chunk
                # that was already written is accepted again.
                st, _ = self.ack(seqs[-1], 3.0)
                if st == 0:
                    break
                if st is not None and attempt == 3:
                    raise RuntimeError('FW_CHUNK: ' + STATUS.get(st, str(st)))
            else:
                raise TimeoutError('chunks not acknowledged')
            done = min(len(image), (w + 8) * chunk)
            print(f'\r  {done}/{len(image)} bytes  {100 * done // len(image)} %', end='', flush=True)
        print(f'  ({time.time() - t0:.1f} s)')
        st, _ = self.request(FW_END, timeout=5.0, retries=0)   # the Daisy checks the SHA-256 first
        if st != 0:
            raise RuntimeError('FW_END: ' + STATUS.get(st, str(st)))
        # then it installs (a few seconds) and reboots; FW_PROGRESS stage 4 = done, 255 = failed
        end = time.time() + 30
        while time.time() < end:
            self._pump()
            for i, (t, sq, p) in enumerate(self.frames):
                if t == FW_PROGRESS and len(p) >= 2 and p[1] in (4, 255):
                    del self.frames[i]
                    if p[1] == 255:
                        raise RuntimeError('the Daisy could not install the update; it keeps the old firmware')
                    return
        raise TimeoutError('no install result from the Daisy within 30 s')

    def set_param(self, slot, param, value):
        self.send(SET_PARAM, struct.pack('<BBf', slot, param, value))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('-v', action='store_true', help='show the amp log')
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('ir-convert'); c.add_argument('wav'); c.add_argument('out')
    c = sub.add_parser('ir-upload'); c.add_argument('port'); c.add_argument('file')
    c.add_argument('--slot', type=int, help='Cab block slot (1-8) to switch to this IR')
    c.add_argument('--name', help='name shown in the app (default: the file name)')
    c = sub.add_parser('capture-upload'); c.add_argument('port'); c.add_argument('file')
    c.add_argument('--slot', type=int, help='Capture block slot (1-8) to switch to this capture')
    c.add_argument('--name', help='name shown in the app (default: the file name)')
    c = sub.add_parser('files'); c.add_argument('port')
    c = sub.add_parser('delete'); c.add_argument('port'); c.add_argument('id')
    c = sub.add_parser('daisy-flash'); c.add_argument('port'); c.add_argument('bin', help='Daisy image (firmware/daisy/build/pocket_amp.bin)')
    c = sub.add_parser('esp-flash'); c.add_argument('port'); c.add_argument('bin', help='ESP-IDF app image (build/pocket_amp_esp32.bin)')
    a = ap.parse_args()

    if a.cmd == 'ir-convert':
        data = wav_to_pair(a.wav)
        open(a.out, 'wb').write(data)
        print(f'{a.out}: {(len(data) - 16) // 4} samples, id {file_id(data):06x}')
        return
    amp = Amp(a.port, a.v)
    try:
        if a.cmd == 'files':
            kinds = {1: 'capture', 2: 'IR', 3: 'backup'}
            files = amp.list_files(0)
            for fid, size, name in files:
                print(f'{fid:06x}  {size:6d} B  {name}')
            if not files:
                print('no files')
        elif a.cmd == 'delete':
            st, _ = amp.request(FILE_DELETE, struct.pack('<I', int(a.id, 16)))
            print('deleted' if st == 0 else 'error: ' + STATUS.get(st, str(st)))
        elif a.cmd == 'daisy-flash':
            image = open(a.bin, 'rb').read()
            sp, reset = struct.unpack_from('<II', image, 0) if len(image) >= 8 else (0, 0)
            if not (0x20000000 <= sp <= 0x24080000 and 0x24000000 <= reset < 0x24078000):
                raise SystemExit(f'{a.bin} is not a Daisy firmware image (expected firmware/daisy/build/pocket_amp.bin)')
            before = amp.daisy_version()
            if before is None:
                raise SystemExit('no answer from the Daisy: wrong port, or the amp is not running its firmware '
                                 '(then use `make program-dfu`)')
            print(f'Daisy firmware {before}: sending {len(image)} bytes')
            try:
                amp.daisy_flash(image)
            except RuntimeError as e:
                if 'UNKNOWN_TYPE' in str(e):
                    raise SystemExit('this Daisy firmware is older than 0.3 and cannot update itself: '
                                     'flash it once with `make program-dfu`')
                raise
            print('installed; the Daisy is rebooting')
            amp.close()
            after, t_end = None, time.time() + 25
            while after is None and time.time() < t_end:   # its USB port goes away and comes back
                time.sleep(1)
                try:
                    amp = Amp(a.port, a.v)
                    after = amp.daisy_version()
                    if after is None:
                        amp.close()
                except (Exception, SystemExit):   # not back on USB yet
                    pass
            print(f'Daisy back: firmware {after}' if after else 'the Daisy did not answer within 25 s')
            if after is None:
                return
        elif a.cmd == 'esp-flash':
            image = open(a.bin, 'rb').read()
            if not image or image[0] != 0xE9:
                raise SystemExit(f'{a.bin} is not an ESP32 app image (expected build/pocket_amp_esp32.bin)')
            before = amp.esp_info()
            if before is None:
                raise SystemExit('no answer from the ESP32 through the Daisy: is the Daisy firmware new enough '
                                 '(USB pass-through), and is the ESP32 running?')
            print(f'ESP32 "{before[0]}" firmware {before[1]}: sending {len(image)} bytes')
            amp.esp_flash(image)
            print('verified; the ESP32 is rebooting into the new firmware')
            after, t_end = None, time.time() + 20
            time.sleep(3)
            while after is None and time.time() < t_end:
                after = amp.esp_info(1.0)
            print(f'ESP32 back: firmware {after[1]}' if after else 'the ESP32 did not answer within 20 s')
        elif a.cmd == 'capture-upload':
            data = open(a.file, 'rb').read()
            if data[:4] != b'BMAN':  # "NAMB" as a little-endian u32
                print('not a .namb file: convert the .nam in the app, or with TONE3000\'s nam2namb')
                return 1
            name = a.name or a.file.replace('\\', '/').split('/')[-1].rsplit('.', 1)[0]
            print(f'uploading "{name}" ({len(data)} bytes)')
            fid = amp.upload(1, name, data)
            print(f'stored as {fid:06x}')
            if a.slot:
                amp.set_param(a.slot - 1, 0, float(fid))
                print(f'slot {a.slot} Capture now plays it (edit buffer; save the preset to keep it)')
            t_end = time.time() + 1.0
            while time.time() < t_end:
                amp._pump()
        elif a.cmd == 'ir-upload':
            data = open(a.file, 'rb').read()
            if data[:4] != b'PAIR':
                data = wav_to_pair(a.file)
            name = a.name or a.file.replace('\\', '/').split('/')[-1].rsplit('.', 1)[0]
            print(f'uploading "{name}" ({len(data)} bytes)')
            fid = amp.upload(2, name, data)
            print(f'stored as {fid:06x}')
            if a.slot:
                amp.set_param(a.slot - 1, 1, float(fid))
                print(f'slot {a.slot} Cab now uses it (edit buffer; save the preset to keep it)')
            t_end = time.time() + 0.5
            while time.time() < t_end:
                amp._pump()
    finally:
        amp.close()


if __name__ == '__main__':
    sys.exit(main())
