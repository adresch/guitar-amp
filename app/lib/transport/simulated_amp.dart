// A demo amp that speaks the real protocol, so the whole app works without hardware.
// Its catalog and factory presets come from the firmware itself
// (assets/firmware_catalog.json, written by `make export` in firmware/daisy/host).
import 'dart:async';
import 'dart:convert';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:crypto/crypto.dart' show sha256;

import '../protocol/protocol.dart';
import 'transport.dart';

class SimulatedAmp implements AmpTransport {
  SimulatedAmp(this._catalogJson);

  /// Contents of assets/firmware_catalog.json.
  final String _catalogJson;

  @override
  String get name => 'Demo amp (simulated)';

  final _frames = StreamController<Uint8List>.broadcast();
  final _connected = StreamController<bool>.broadcast();
  @override
  Stream<Uint8List> get frames => _frames.stream;
  @override
  Stream<bool> get connected => _connected.stream;

  late List<BlockDesc> _blocks;
  late int _hash;
  late List<Preset> _bank;
  late Preset _edit;
  int _current = 0;
  bool _dirty = false;
  final Map<int, double> _globals = {
    GlobalKeys.inputGain: 0, GlobalKeys.btLevel: -6, GlobalKeys.usbLevel: 0, GlobalKeys.master: 0.7,
    GlobalKeys.tunerRef: 440, GlobalKeys.led: 40, GlobalKeys.autoOff: 0, GlobalKeys.usbMonitor: 0,
  };
  bool _tuner = false, _meters = false;
  Timer? _tick;
  int _ticks = 0;
  final _rng = math.Random(7);
  double _tunerHz = 108.4;

  /// Simulated BLE latency.
  Duration latency = const Duration(milliseconds: 12);

  /// Bluetooth (ESP32) firmware version, kept across reconnects so a demo update shows up.
  List<int> espFw = [0, 1, 0];

  /// Tests: drop this chunk offset once, like a lost BLE packet, to exercise the window resend.
  int? dropEspChunkOnce;

  // ESP32 update in progress (mirrors firmware/esp32/core/pa_bridge.c).
  BytesBuilder? _ota;
  int _otaSize = 0, _otaChunk = 0;
  List<int> _otaSha = const [];

  @override
  Future<void> connect() async {
    final j = jsonDecode(_catalogJson) as Map<String, dynamic>;
    _hash = j['catalogHash'] as int;
    _blocks = [
      for (final b in j['blocks'] as List)
        BlockDesc(
          b['typeId'] as int,
          b['key'] as String,
          b['name'] as String,
          b['cpuCost'] as int,
          b['stereo'] as bool,
          [
            for (final p in b['params'] as List)
              ParamDesc(p['key'] as String, p['name'] as String, p['unit'] as int, p['curve'] as int, p['flags'] as int,
                  (p['min'] as num).toDouble(), (p['max'] as num).toDouble(), (p['def'] as num).toDouble(),
                  [for (final e in p['enum'] as List) e as String]),
          ],
        ),
    ];
    _bank = [
      for (final p in j['presets'] as List)
        Preset(
          name: p['name'] as String,
          levelDb: (p['levelDb'] as num).toDouble(),
          tempoX10: ((p['tempo'] as num) * 10).round(),
          slots: [
            for (final s in p['slots'] as List)
              Slot(s['typeId'] as int, s['enabled'] as bool, [
                for (final v in s['values'] as List) (v as num).toDouble(),
                for (var i = (s['values'] as List).length; i < maxParams; i++) 0.0,
              ]),
          ],
        ),
    ];
    _edit = _bank[0].copy();
    await Future<void>.delayed(const Duration(milliseconds: 400));
    _tick = Timer.periodic(const Duration(milliseconds: 50), (_) => _onTick());
    _connected.add(true);
  }

  @override
  Future<void> disconnect() async {
    _tick?.cancel();
    _connected.add(false);
  }

  @override
  Future<void> send(Uint8List bytes) async {
    final f = Frame.decode(bytes);
    if (f == null) return;
    await Future<void>.delayed(latency);
    _handle(f);
  }

  void _out(int type, int seq, [List<int> payload = const []]) =>
      _frames.add(Frame(type, seq, Uint8List.fromList(payload)).encode());

  void _ack(int seq, int status) => _out(Msg.ack, seq, [status, 0, 0]);

  BlockDesc? _find(int typeId) {
    for (final b in _blocks) {
      if (b.typeId == typeId) return b;
    }
    return null;
  }

  int _cpu(Preset p) => p.slots.fold(0, (a, s) => a + (_find(s.typeId)?.cpuCost ?? 0));

  int _check(Preset p) {
    final amps = p.slots.where((s) => s.typeId >> 8 == 3).length;
    final cabs = p.slots.where((s) => s.typeId >> 8 == 4).length;
    if (amps > 1 || cabs > 1) return Status.badArg;
    if (_cpu(p) > 900) return Status.cpuLimit;
    return Status.ok;
  }

  List<int> _presetData(int index) {
    final edit = index == editBuffer;
    final p = edit ? _edit : _bank[index];
    return [edit ? _current : index, edit && _dirty ? 1 : 0, 0, ...p.encode()];
  }

  void _presetChanged() => _out(Msg.presetChanged, 0, [_current, _dirty ? 1 : 0]);

  void _handle(Frame f) {
    final r = f.reader;
    final s = f.seq;
    switch (f.type) {
      case Msg.hello:
        final w = ByteWriter()
          ..u8(1)
          ..u8(0)
          ..bytes([0, 1, 0, ...espFw])
          ..u8(1)
          ..str('DEMO00000000', 12)
          ..u32(_hash)
          ..u8(presetCount)
          ..u8(slotCount);
        _out(Msg.helloResp, s, w.take());
        _sendStatus();
      case Msg.ping:
        _ack(s, Status.ok);
      case Msg.getCatalog:
        final i = r.u16();
        if (i >= _blocks.length) return _ack(s, Status.notFound);
        final b = _blocks[i];
        final w = ByteWriter()
          ..u16(_blocks.length)
          ..u16(i)
          ..u16(b.typeId)
          ..str(b.key, 24)
          ..str(b.name, 20)
          ..u16(b.cpuCost)
          ..u8(b.stereo ? 1 : 0)
          ..u8(b.params.length);
        for (final p in b.params) {
          w
            ..str(p.key, 16)
            ..str(p.name, 16)
            ..u8(p.unit)
            ..u8(p.curve)
            ..u8(p.flags)
            ..f32(p.min)
            ..f32(p.max)
            ..f32(p.def)
            ..u8(p.enumLabels.length);
          for (final e in p.enumLabels) {
            w.str(e, 12);
          }
        }
        _out(Msg.catalogEntry, s, w.take());
      case Msg.getPresetList:
        final first = r.u8();
        var count = math.min(r.u8(), 16);
        if (first >= presetCount) return _ack(s, Status.badArg);
        count = math.min(count, presetCount - first);
        final w = ByteWriter()
          ..u8(first)
          ..u8(count);
        for (var i = first; i < first + count; i++) {
          final p = _bank[i];
          final amp = p.slots.firstWhere((x) => x.typeId >> 8 == 3, orElse: Slot.empty);
          w
            ..str(p.name, 24)
            ..u16(amp.typeId)
            ..u8(p.flags);
        }
        _out(Msg.presetList, s, w.take());
      case Msg.getPreset:
        final i = r.u8();
        if (i != editBuffer && i >= presetCount) return _ack(s, Status.badArg);
        _out(Msg.presetData, s, _presetData(i));
      case Msg.loadPreset:
        final i = r.u8();
        if (i >= presetCount) return _ack(s, Status.badArg);
        _current = i;
        _edit = _bank[i].copy();
        _dirty = false;
        _ack(s, Status.ok);
        _presetChanged();
      case Msg.savePreset:
        final i = r.u8();
        final hasData = r.u8() != 0;
        if (i >= presetCount) return _ack(s, Status.badArg);
        if (hasData) {
          final p = Preset.decode(r);
          final st = _check(p);
          if (st != Status.ok) return _ack(s, st);
          _bank[i] = p;
          if (i == _current) {
            _edit = p.copy();
            _dirty = false;
          }
        } else {
          _bank[i] = _edit.copy();
          _current = i;
          _dirty = false;
        }
        _ack(s, Status.ok);
        _presetChanged();
      case Msg.renamePreset:
        final i = r.u8();
        final name = r.str(24);
        if (i >= presetCount) return _ack(s, Status.badArg);
        _bank[i].name = name;
        if (i == _current) _edit.name = name;
        _ack(s, Status.ok);
      case Msg.movePreset:
        final from = r.u8(), to = r.u8();
        if (from >= presetCount || to >= presetCount) return _ack(s, Status.badArg);
        final p = _bank.removeAt(from);
        _bank.insert(to, p);
        if (_current == from) {
          _current = to;
        } else if (from < to && _current > from && _current <= to) {
          _current--;
        } else if (from > to && _current >= to && _current < from) {
          _current++;
        }
        _ack(s, Status.ok);
        _presetChanged();
      case Msg.clearPreset:
        final i = r.u8();
        if (i >= presetCount) return _ack(s, Status.badArg);
        _bank[i] = Preset(name: 'Init', slots: [
          _defaultSlot(0x0301),
          _defaultSlot(0x0401),
          for (var k = 2; k < slotCount; k++) Slot.empty(),
        ]);
        if (i == _current) {
          _edit = _bank[i].copy();
          _dirty = false;
        }
        _ack(s, Status.ok);
      case Msg.setParam:
        final slot = r.u8(), param = r.u8();
        final v = r.f32();
        final d = slot < slotCount ? _find(_edit.slots[slot].typeId) : null;
        if (d == null || param >= d.params.length) return;
        _edit.slots[slot].values[param] = d.params[param].clamp(v);
        _dirty = true;
      case Msg.setBlock:
        final slot = r.u8();
        final type = r.u16();
        if (slot >= slotCount) return _ack(s, Status.badArg);
        if (type != 0 && _find(type) == null) return _ack(s, Status.notFound);
        final cand = _edit.copy();
        cand.slots[slot] = type == 0 ? Slot.empty() : _defaultSlot(type);
        final st = _check(cand);
        if (st != Status.ok) return _ack(s, st);
        _edit = cand;
        _dirty = true;
        _ack(s, Status.ok);
      case Msg.setBlockEnabled:
        final slot = r.u8();
        final on = r.u8() != 0;
        if (slot >= slotCount || _edit.slots[slot].isEmpty) return _ack(s, Status.badArg);
        _edit.slots[slot].enabled = on;
        _dirty = true;
        _ack(s, Status.ok);
      case Msg.moveBlock:
        final from = r.u8(), to = r.u8();
        if (from >= slotCount || to >= slotCount) return _ack(s, Status.badArg);
        final sl = _edit.slots.removeAt(from);
        _edit.slots.insert(to, sl);
        _dirty = true;
        _ack(s, Status.ok);
      case Msg.setPresetField:
        final field = r.u8();
        switch (field) {
          case 1:
            _edit.tempoX10 = (r.f32() * 10).round().clamp(300, 3000);
          case 2:
            _edit.levelDb = r.f32().clamp(-20, 6).toDouble();
          case 3:
            _edit.name = r.str(24);
          case 4:
            _edit.flags = r.f32() != 0 ? (_edit.flags | 1) : (_edit.flags & ~1);
          default:
            return _ack(s, Status.badArg);
        }
        _dirty = true;
        _ack(s, Status.ok);
      case Msg.getGlobals:
        final w = ByteWriter()..u8(_globals.length);
        _globals.forEach((k, v) => w
          ..u8(k)
          ..f32(v));
        _out(Msg.globals, s, w.take());
      case Msg.setGlobal:
        final k = r.u8();
        final v = r.f32();
        if (k == GlobalKeys.meterOn) {
          _meters = v != 0;
          return _ack(s, Status.ok);
        }
        if (!_globals.containsKey(k) || k == GlobalKeys.master) return _ack(s, Status.badArg);
        _globals[k] = v;
        _ack(s, Status.ok);
      case Msg.tuner:
        _tuner = r.u8() != 0;
        _tunerHz = 104 + _rng.nextDouble() * 10;
        _ack(s, Status.ok);
      case Msg.btGetInfo:
        final w = ByteWriter()
          ..str('PocketAmp-DEMO', 24)
          ..u8(0)
          ..u8(0)
          ..u8(0)
          ..bytes(espFw);
        _out(Msg.btInfo, s, w.take());
      case Msg.espFwBegin:
        final size = r.u32();
        _otaSha = f.payload.sublist(4, 36);
        if (size == 0) return _ack(s, Status.storageError);
        _ota = BytesBuilder();
        _otaSize = size;
        _otaChunk = 0;
        _out(Msg.ack, s, [Status.ok, 508 & 0xFF, 508 >> 8]); // detail = max chunk
      case Msg.espFwChunk:
        final ota = _ota;
        if (ota == null) return _ack(s, Status.wrongState);
        final off = r.u32();
        final data = f.payload.sublist(4);
        if (off == dropEspChunkOnce) {
          dropEspChunkOnce = null;
          return; // lost on the way: no ACK, and the chunks after it are refused
        }
        if (off + data.length > _otaSize) return _ack(s, Status.badArg);
        if (_otaChunk == 0) _otaChunk = data.length;
        final windowEnd = (off ~/ _otaChunk) % 8 == 7 || off + data.length == _otaSize;
        if (off + data.length <= ota.length) {
          if (windowEnd) _ack(s, Status.ok);
          return;
        }
        if (off != ota.length) return _ack(s, Status.wrongState);
        ota.add(data);
        if (windowEnd) _ack(s, Status.ok);
      case Msg.espFwEnd:
        final ota = _ota;
        _ota = null;
        if (ota == null) return _ack(s, Status.wrongState);
        final image = ota.takeBytes();
        if (image.length != _otaSize) return _ack(s, Status.badArg);
        if (sha256.convert(image).bytes.toString() != _otaSha.toString()) return _ack(s, Status.crcMismatch);
        _ack(s, Status.ok);
        // The new image's version, from its ESP-IDF app description (offset 0x20 + 0x10, "x.y.z").
        final m = RegExp(r'(\d+)\.(\d+)\.(\d+)').firstMatch(String.fromCharCodes(image.sublist(0x30, math.min(image.length, 0x50)).where((b) => b != 0)));
        espFw = m == null ? [espFw[0], espFw[1], espFw[2] + 1] : [for (var i = 1; i <= 3; i++) int.parse(m.group(i)!)];
      default:
        if (s != 0) _ack(s, Status.unknownType);
    }
  }

  Slot _defaultSlot(int type) {
    final d = _find(type)!;
    return Slot(type, true, [for (var i = 0; i < maxParams; i++) i < d.params.length ? d.params[i].def : 0.0]);
  }

  void _sendStatus() {
    final cpu = (_cpu(_edit) / 10 + 4 + _rng.nextDouble() * 2).round();
    final w = ByteWriter()
      ..u8(batteryNone)
      ..u8(0)
      ..u16(0xFFFF)
      ..u8(1)
      ..u8(0)
      ..u8(cpu)
      ..u8(0)
      ..u32(3);
    _out(Msg.status, 0, w.take());
  }

  void _onTick() {
    _ticks++;
    if (_ticks % 100 == 0) _sendStatus();
    if (_tuner) {
      // a string being tuned up towards A2, with a little wobble
      _tunerHz += (110 - _tunerHz) * 0.04 + (_rng.nextDouble() - 0.5) * 0.08;
      final ref = _globals[GlobalKeys.tunerRef] ?? 440;
      final midi = 69 + 12 * math.log(_tunerHz / ref) / math.ln2;
      final n = midi.round();
      final w = ByteWriter()
        ..u8(n % 12)
        ..u8(n ~/ 12 - 1)
        ..u8(((midi - n) * 100).round().clamp(-50, 50))
        ..f32(_tunerHz);
      _out(Msg.tunerData, 0, w.take());
    }
    if (_meters && _ticks % 2 == 0) {
      final inDb = -18 - _rng.nextInt(12), outDb = -12 - _rng.nextInt(10);
      _out(Msg.levelMeter, 0, [inDb & 0xFF, outDb & 0xFF, 0]);
    }
  }
}
