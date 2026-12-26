// Dart side of docs/protocol.md: framing, CRC, BLE fragmentation and the data model.
// Keep in sync with firmware/common/pa_protocol.h.
import 'dart:math' as math;
import 'dart:typed_data';

class Msg {
  static const hello = 0x01, helloResp = 0x02, ping = 0x03;
  static const getCatalog = 0x10, catalogEntry = 0x11;
  static const getPresetList = 0x20, presetList = 0x21, getPreset = 0x22, presetData = 0x23;
  static const loadPreset = 0x24, savePreset = 0x25, renamePreset = 0x26, movePreset = 0x27, clearPreset = 0x28;
  static const setParam = 0x30, setBlock = 0x31, setBlockEnabled = 0x32, moveBlock = 0x33;
  static const setPresetField = 0x34, paramChanged = 0x35, chainChanged = 0x36;
  static const getGlobals = 0x40, globals = 0x41, setGlobal = 0x42;
  static const tuner = 0x50, tunerData = 0x51;
  static const status = 0x60, presetChanged = 0x61, levelMeter = 0x62;
  static const fileList = 0x70, fileListResp = 0x71, fileBegin = 0x72, fileChunk = 0x73;
  static const fileEnd = 0x74, fileDelete = 0x75, fileAdded = 0x76;
  static const ack = 0x7F;
  static const fwBegin = 0x80, fwChunk = 0x81, fwEnd = 0x82, fwProgress = 0x83;
  static const btGetInfo = 0xE0, btInfo = 0xE1, btSetName = 0xE2, btForgetAll = 0xE3;
  static const espFwBegin = 0xE4, espFwChunk = 0xE5, espFwEnd = 0xE6, espFwProgress = 0xE7;
}

/// Which chip a firmware image is for, from its first bytes (§4.9). null = not a firmware image.
enum FirmwareTarget { daisy, esp32 }

FirmwareTarget? firmwareTarget(Uint8List b) {
  if (b.length < 8) return null;
  if (b[0] == 0xE9) return FirmwareTarget.esp32;   // ESP-IDF app image magic
  final d = ByteData.sublistView(b);
  final sp = d.getUint32(0, Endian.little), reset = d.getUint32(4, Endian.little);
  // A Daisy (BOOT_SRAM) app: initial stack pointer in DTCM or AXI SRAM, reset vector in AXI SRAM.
  final spOk = (sp >= 0x20000000 && sp <= 0x20020000) || (sp >= 0x24000000 && sp <= 0x24080000);
  final resetOk = reset >= 0x24000000 && reset < 0x24078000 && reset & 1 == 1;
  return spOk && resetOk ? FirmwareTarget.daisy : null;
}

/// A file stored on the amp (§3.6). kind 1 capture, 2 cab IR, 3 backup.
class AmpFile {
  const AmpFile(this.id, this.size, this.name);
  final int id, size;
  final String name;
}

class FileKind {
  static const capture = 1, ir = 2, backup = 3;
}

class Status {
  static const ok = 0, badFrame = 1, unknownType = 2, badArg = 3, busy = 4, notFound = 5, cpuLimit = 6;
  static const storageFull = 7, storageError = 8, crcMismatch = 9, wrongState = 10, versionMismatch = 11;
  static String describe(int s) => const {
        0: 'OK', 1: 'Bad frame', 2: 'Not supported by this firmware', 3: 'Not allowed here',
        4: 'Amp is busy', 5: 'Not found', 6: 'Not enough DSP power for that', 7: 'Storage full',
        8: 'Storage error', 9: 'Checksum mismatch', 10: 'Wrong state', 11: 'Version mismatch',
      }[s] ??
      'Error $s';
}

class Units {
  static const none = 0, db = 1, ms = 2, hz = 3, pct = 4, note = 5, enumeration = 6, file = 7, knob10 = 8;
}

class GlobalKeys {
  static const inputGain = 1, btLevel = 2, usbLevel = 3, master = 4, lineOut = 5, tunerRef = 6, led = 7;
  static const autoOff = 8, usbMonitor = 9, meterOn = 100;
}

const int presetCount = 64, slotCount = 8, maxParams = 10, presetSize = 520, editBuffer = 255;
const int batteryNone = 255;

// BLE (Nordic UART UUIDs)
const String bleService = '6e400001-b5a3-f393-e0a9-e50e24dcca9e';
const String bleRx = '6e400002-b5a3-f393-e0a9-e50e24dcca9e';
const String bleTx = '6e400003-b5a3-f393-e0a9-e50e24dcca9e';

int crc16(List<int> data, [int start = 0, int? end]) {
  var crc = 0xFFFF;
  for (var i = start; i < (end ?? data.length); i++) {
    crc ^= data[i] << 8;
    for (var b = 0; b < 8; b++) {
      crc = (crc & 0x8000) != 0 ? ((crc << 1) ^ 0x1021) & 0xFFFF : (crc << 1) & 0xFFFF;
    }
  }
  return crc;
}

class Frame {
  final int type, seq;
  final Uint8List payload;
  Frame(this.type, this.seq, this.payload);

  Uint8List encode() {
    final out = Uint8List(payload.length + 6);
    out[0] = type;
    out[1] = seq;
    out[2] = payload.length & 0xFF;
    out[3] = payload.length >> 8;
    out.setRange(4, 4 + payload.length, payload);
    final c = crc16(out, 0, 4 + payload.length);
    out[4 + payload.length] = c & 0xFF;
    out[5 + payload.length] = c >> 8;
    return out;
  }

  static Frame? decode(List<int> b) {
    if (b.length < 6) return null;
    final len = b[2] | (b[3] << 8);
    if (len > 1024 || b.length != len + 6) return null;
    final c = b[4 + len] | (b[5 + len] << 8);
    if (c != crc16(b, 0, 4 + len)) return null;
    return Frame(b[0], b[1], Uint8List.fromList(b.sublist(4, 4 + len)));
  }

  ByteReader get reader => ByteReader(payload);
}

/// Splits frames into BLE writes with the 1-byte fragment header (protocol §1.3).
class Fragmenter {
  int _ctr = 0;
  List<Uint8List> split(Uint8List frame, int mtu) {
    final chunk = (mtu - 3 - 1).clamp(19, 508);
    final out = <Uint8List>[];
    var off = 0;
    do {
      final n = (frame.length - off) < chunk ? frame.length - off : chunk;
      final pkt = Uint8List(n + 1);
      pkt[0] = (_ctr & 0x3F) | (off == 0 ? 0x80 : 0) | (off + n == frame.length ? 0x40 : 0);
      pkt.setRange(1, n + 1, frame, off);
      out.add(pkt);
      _ctr = (_ctr + 1) & 0x3F;
      off += n;
    } while (off < frame.length);
    return out;
  }

  void reset() => _ctr = 0;
}

/// Rebuilds frames from BLE notifications.
class Reassembler {
  final _buf = BytesBuilder();
  bool _active = false;
  int _next = 0;

  /// Returns a complete frame's bytes, or null.
  Uint8List? add(List<int> pkt) {
    if (pkt.length < 2) return null;
    final h = pkt[0], ctr = h & 0x3F;
    if ((h & 0x80) != 0) {
      _buf.clear();
      _active = true;
    } else if (!_active || ctr != _next) {
      _active = false;
      return null;
    }
    _next = (ctr + 1) & 0x3F;
    _buf.add(pkt.sublist(1));
    if ((h & 0x40) != 0) {
      _active = false;
      return _buf.takeBytes();
    }
    return null;
  }

  void reset() {
    _buf.clear();
    _active = false;
  }
}

// ------------------------------------------------------------------ byte helpers
class ByteWriter {
  final _b = BytesBuilder();
  void u8(int v) => _b.addByte(v & 0xFF);
  void u16(int v) => _b.add([v & 0xFF, (v >> 8) & 0xFF]);
  void u32(int v) => _b.add([v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF, (v >> 24) & 0xFF]);
  void f32(double v) => _b.add((ByteData(4)..setFloat32(0, v, Endian.little)).buffer.asUint8List());
  void str(String s, int field) {
    final bytes = List<int>.filled(field, 0);
    final src = s.codeUnits.where((c) => c < 128).toList();
    for (var i = 0; i < src.length && i < field - 1; i++) {
      bytes[i] = src[i];
    }
    _b.add(bytes);
  }

  void bytes(List<int> b) => _b.add(b);
  Uint8List take() => _b.takeBytes();
}

class ByteReader {
  final ByteData _d;
  final Uint8List _u;
  int pos = 0;
  ByteReader(Uint8List u)
      : _u = u,
        _d = ByteData.sublistView(u);
  int get remaining => _u.length - pos;
  int u8() => _u[pos++];
  int i8() => _d.getInt8(pos++);
  int u16() {
    final v = _d.getUint16(pos, Endian.little);
    pos += 2;
    return v;
  }

  int u32() {
    final v = _d.getUint32(pos, Endian.little);
    pos += 4;
    return v;
  }

  double f32() {
    final v = _d.getFloat32(pos, Endian.little);
    pos += 4;
    return v;
  }

  String str(int field) {
    final raw = _u.sublist(pos, pos + field);
    pos += field;
    final end = raw.indexOf(0);
    return String.fromCharCodes(end < 0 ? raw : raw.sublist(0, end));
  }

  Uint8List bytes(int n) {
    final b = Uint8List.fromList(_u.sublist(pos, pos + n));
    pos += n;
    return b;
  }
}

// ------------------------------------------------------------------ data model
class ParamDesc {
  final String key, name;
  final int unit, curve, flags;
  final double min, max, def;
  final List<String> enumLabels;
  const ParamDesc(this.key, this.name, this.unit, this.curve, this.flags, this.min, this.max, this.def, this.enumLabels);

  bool get hidden => flags & 2 != 0;
  bool get main => flags & 4 != 0;
  bool get syncable => flags & 1 != 0;
  bool get isEnum => unit == Units.enumeration;
  bool get isLog => curve == 1;

  double clamp(double v) {
    var x = v.clamp(min, max).toDouble();
    if (curve == 2 || isEnum || unit == Units.file) x = x.roundToDouble();
    return x;
  }

  /// value <-> knob position 0..1 (log curves feel right for Hz and ms)
  double toNorm(double v) {
    if (max <= min) return 0;
    if (isLog && min > 0) {
      return ((_ln(v) - _ln(min)) / (_ln(max) - _ln(min))).clamp(0.0, 1.0);
    }
    return ((v - min) / (max - min)).clamp(0.0, 1.0);
  }

  double fromNorm(double n) {
    n = n.clamp(0.0, 1.0);
    if (isLog && min > 0) return clamp(_exp(_ln(min) + n * (_ln(max) - _ln(min))));
    return clamp(min + n * (max - min));
  }

  String format(double v) {
    switch (unit) {
      case Units.enumeration:
        final i = v.round();
        return i >= 0 && i < enumLabels.length ? enumLabels[i] : '$i';
      case Units.db:
        return '${v >= 0 ? '+' : ''}${v.toStringAsFixed(1)} dB';
      case Units.ms:
        return v >= 1000 ? '${(v / 1000).toStringAsFixed(2)} s' : '${v.round()} ms';
      case Units.hz:
        return v >= 1000 ? '${(v / 1000).toStringAsFixed(1)} kHz' : (v < 10 ? '${v.toStringAsFixed(2)} Hz' : '${v.round()} Hz');
      case Units.pct:
        return '${v.round()}%';
      case Units.knob10:
        return v.toStringAsFixed(1);
      case Units.file:
        return v == 0 ? 'Built-in' : 'File ${v.round()}';
      default:
        return v.toStringAsFixed(2);
    }
  }
}

double _ln(double x) => x <= 0 ? -30 : math.log(x);
double _exp(double x) => math.exp(x);

class BlockDesc {
  final int typeId;
  final String key, name;
  final int cpuCost;
  final bool stereo;
  final List<ParamDesc> params;
  const BlockDesc(this.typeId, this.key, this.name, this.cpuCost, this.stereo, this.params);

  int get category => typeId >> 8;
  String get categoryName => const {
        1: 'Dynamics', 2: 'Drive', 3: 'Amp', 4: 'Cab', 5: 'EQ', 6: 'Modulation', 7: 'Delay', 8: 'Reverb', 9: 'Utility',
      }[category] ??
      'Other';
  int paramIndex(String key) => params.indexWhere((p) => p.key == key);

  static BlockDesc decodeEntry(ByteReader r) {
    r.u16(); // count
    r.u16(); // index
    final typeId = r.u16();
    final key = r.str(24), name = r.str(20);
    final cpu = r.u16();
    final stereo = r.u8() != 0;
    final pc = r.u8();
    final params = <ParamDesc>[];
    for (var i = 0; i < pc; i++) {
      final k = r.str(16), n = r.str(16);
      final unit = r.u8(), curve = r.u8(), flags = r.u8();
      final mn = r.f32(), mx = r.f32(), df = r.f32();
      final ec = r.u8();
      final labels = [for (var e = 0; e < ec; e++) r.str(12)];
      params.add(ParamDesc(k, n, unit, curve, flags, mn, mx, df, labels));
    }
    return BlockDesc(typeId, key, name, cpu, stereo, params);
  }
}

class Slot {
  int typeId;
  bool enabled;
  List<double> values;
  Slot(this.typeId, this.enabled, this.values);
  Slot.empty()
      : typeId = 0,
        enabled = false,
        values = List.filled(maxParams, 0);
  bool get isEmpty => typeId == 0;
  Slot copy() => Slot(typeId, enabled, List.of(values));
}

class Preset {
  int flags, tempoX10;
  String name;
  double levelDb;
  List<Slot> slots;
  Preset({this.flags = 0, this.tempoX10 = 1200, this.name = 'Init', this.levelDb = 0, List<Slot>? slots})
      : slots = slots ?? List.generate(slotCount, (_) => Slot.empty());

  bool get favorite => flags & 1 != 0;
  Preset copy() => Preset(flags: flags, tempoX10: tempoX10, name: name, levelDb: levelDb, slots: [for (final s in slots) s.copy()]);

  static Preset decode(ByteReader r) {
    r.u8(); // format
    final flags = r.u8();
    final tempo = r.u16();
    final name = r.str(24);
    final level = r.f32();
    r.bytes(8);
    final slots = <Slot>[];
    for (var s = 0; s < slotCount; s++) {
      final t = r.u16();
      final en = r.u8() != 0;
      r.u8();
      final v = [for (var i = 0; i < maxParams; i++) r.f32()];
      r.bytes(16);
      slots.add(Slot(t, en, v));
    }
    return Preset(flags: flags, tempoX10: tempo, name: name, levelDb: level, slots: slots);
  }

  Uint8List encode() {
    final w = ByteWriter()
      ..u8(1)
      ..u8(flags)
      ..u16(tempoX10)
      ..str(name, 24)
      ..f32(levelDb)
      ..bytes(List.filled(8, 0));
    for (final s in slots) {
      w
        ..u16(s.typeId)
        ..u8(s.enabled ? 1 : 0)
        ..u8(0);
      for (var i = 0; i < maxParams; i++) {
        w.f32(i < s.values.length ? s.values[i] : 0);
      }
      w.bytes(List.filled(16, 0));
    }
    return w.take();
  }
}

class PresetSummary {
  final String name;
  final int ampType, flags;
  const PresetSummary(this.name, this.ampType, this.flags);
}

class AmpStatus {
  final int batteryPct, charging, minutesLeft, cpuPct, a2dp, storageFreeMb;
  final bool hpPlugged, usbAudio;
  const AmpStatus({
    this.batteryPct = batteryNone,
    this.charging = 0,
    this.minutesLeft = 0xFFFF,
    this.hpPlugged = false,
    this.usbAudio = false,
    this.cpuPct = 0,
    this.a2dp = 0,
    this.storageFreeMb = 0,
  });
  bool get hasBattery => batteryPct != batteryNone;

  static AmpStatus decode(ByteReader r) => AmpStatus(
        batteryPct: r.u8(),
        charging: r.u8(),
        minutesLeft: r.u16(),
        hpPlugged: r.u8() != 0,
        usbAudio: r.u8() != 0,
        cpuPct: r.u8(),
        a2dp: r.u8(),
        storageFreeMb: r.u32(),
      );
}

class TunerReading {
  final int note, octave, cents;
  final double hz;
  const TunerReading(this.note, this.octave, this.cents, this.hz);
  bool get hasSignal => note != 255;
  static const names = ['C', 'C♯', 'D', 'D♯', 'E', 'F', 'F♯', 'G', 'G♯', 'A', 'A♯', 'B'];
  String get noteName => hasSignal ? names[note] : '–';
}
