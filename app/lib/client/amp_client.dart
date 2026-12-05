// App-side state and protocol logic. Screens read from it and call its actions.
import 'dart:async';

import 'package:flutter/foundation.dart';

import '../protocol/protocol.dart';
import '../transport/transport.dart';

enum LinkState { disconnected, connecting, ready, failed }

class AmpError implements Exception {
  final int status;
  AmpError(this.status);
  @override
  String toString() => Status.describe(status);
}

class AmpClient extends ChangeNotifier {
  AmpTransport? _t;
  final _subs = <StreamSubscription<dynamic>>[];
  final _pending = <int, Completer<Frame>>{};
  int _seq = 0;

  LinkState state = LinkState.disconnected;
  String? error;
  String ampName = '';
  List<int> fwDaisy = [0, 0, 0], fwEsp = [0, 0, 0];
  double connectProgress = 0;

  List<BlockDesc> catalog = [];
  final Map<int, BlockDesc> _byType = {};
  List<PresetSummary?> presets = List.filled(presetCount, null);
  Preset? edit;
  int current = 0;
  bool dirty = false;
  Map<int, double> globals = {};
  AmpStatus status = const AmpStatus();
  TunerReading? tuner;
  bool tunerOn = false;
  int meterIn = -120, meterOut = -120;

  /// The knob currently under a finger: echoes from the amp don't move it.
  (int, int)? grabbed;

  BlockDesc? block(int typeId) => _byType[typeId];
  bool get isReady => state == LinkState.ready;

  int get ampSlot => edit?.slots.indexWhere((s) => s.typeId >> 8 == 3) ?? -1;
  BlockDesc? get ampBlock => ampSlot >= 0 ? block(edit!.slots[ampSlot].typeId) : null;
  int get cabSlot => edit?.slots.indexWhere((s) => s.typeId >> 8 == 4) ?? -1;
  int get cpuCost => edit?.slots.fold<int>(0, (a, s) => a + (block(s.typeId)?.cpuCost ?? 0)) ?? 0;

  // ---------------------------------------------------------------- connection
  Future<void> connect(AmpTransport t) async {
    await disconnect();
    _t = t;
    ampName = t.name;
    state = LinkState.connecting;
    error = null;
    connectProgress = 0;
    notifyListeners();
    try {
      _subs.add(t.frames.listen(_onBytes));
      _subs.add(t.connected.listen((up) {
        if (!up && state == LinkState.ready) {
          state = LinkState.disconnected;
          error = 'Connection lost';
          notifyListeners();
        }
      }));
      await t.connect();

      final h = await request(Msg.hello, [1, 0, 1]);
      final r = h.reader;
      final major = r.u8();
      r.u8();
      fwDaisy = [r.u8(), r.u8(), r.u8()];
      fwEsp = [r.u8(), r.u8(), r.u8()];
      if (major != 1) throw StateError('The amp uses protocol $major; update the ${major > 1 ? 'app' : 'amp'}');

      // catalog
      catalog = [];
      _byType.clear();
      var count = 1;
      for (var i = 0; i < count; i++) {
        final f = await request(Msg.getCatalog, [i & 0xFF, i >> 8]);
        count = ByteData.sublistView(f.payload).getUint16(0, Endian.little);
        final b = BlockDesc.decodeEntry(f.reader);
        catalog.add(b);
        _byType[b.typeId] = b;
        connectProgress = 0.7 * (i + 1) / count;
        notifyListeners();
      }
      await refreshPresetList();
      connectProgress = 0.9;
      await refreshEdit();
      await refreshGlobals();
      connectProgress = 1;
      state = LinkState.ready;
    } catch (e) {
      state = LinkState.failed;
      error = e is TimeoutException ? 'The amp did not answer' : e.toString().replaceFirst('Bad state: ', '');
      await _t?.disconnect();
    }
    notifyListeners();
  }

  Future<void> disconnect() async {
    for (final s in _subs) {
      await s.cancel();
    }
    _subs.clear();
    for (final c in _pending.values) {
      if (!c.isCompleted) c.completeError(StateError('Disconnected'));
    }
    _pending.clear();
    final t = _t;
    _t = null;
    if (t != null) await t.disconnect();
    state = LinkState.disconnected;
    tunerOn = false;
    notifyListeners();
  }

  // ---------------------------------------------------------------- requests
  Future<Frame> request(int type, List<int> payload,
      {Duration timeout = const Duration(milliseconds: 800), int retries = 2}) async {
    final t = _t;
    if (t == null) throw StateError('Not connected');
    _seq = _seq % 255 + 1;
    final seq = _seq;
    final bytes = Frame(type, seq, Uint8List.fromList(payload)).encode();
    for (var attempt = 0;; attempt++) {
      final c = Completer<Frame>();
      _pending[seq] = c;
      await t.send(bytes);
      try {
        final f = await c.future.timeout(timeout);
        if (f.type == Msg.ack && f.payload.isNotEmpty && f.payload[0] != Status.ok) throw AmpError(f.payload[0]);
        return f;
      } on TimeoutException {
        if (attempt >= retries) rethrow;
      } finally {
        _pending.remove(seq);
      }
    }
  }

  void _sendNoReply(int type, List<int> payload) =>
      _t?.send(Frame(type, 0, Uint8List.fromList(payload)).encode());

  void _onBytes(Uint8List bytes) {
    final f = Frame.decode(bytes);
    if (f == null) return;
    if (f.seq != 0) {
      _pending[f.seq]?.complete(f);
      return;
    }
    _onEvent(f);
  }

  void _onEvent(Frame f) {
    final r = f.reader;
    switch (f.type) {
      case Msg.status:
        status = AmpStatus.decode(r);
      case Msg.presetChanged:
        current = r.u8();
        dirty = r.u8() != 0;
        unawaited(refreshEdit());
      case Msg.paramChanged:
        final slot = r.u8(), param = r.u8();
        final v = r.f32();
        if (grabbed != (slot, param) && edit != null && slot < slotCount) edit!.slots[slot].values[param] = v;
      case Msg.chainChanged:
        _applyPresetData(r);
      case Msg.tunerData:
        tuner = TunerReading(r.u8(), r.i8(), r.i8(), r.f32());
      case Msg.levelMeter:
        meterIn = r.i8();
        meterOut = r.i8();
      default:
        return;
    }
    notifyListeners();
  }

  void _applyPresetData(ByteReader r) {
    current = r.u8();
    dirty = r.u8() != 0;
    r.u8();
    edit = Preset.decode(r);
  }

  // ---------------------------------------------------------------- reads
  Future<void> refreshPresetList() async {
    for (var first = 0; first < presetCount; first += 16) {
      final f = await request(Msg.getPresetList, [first, 16]);
      final r = f.reader;
      final start = r.u8(), n = r.u8();
      for (var i = 0; i < n; i++) {
        presets[start + i] = PresetSummary(r.str(24), r.u16(), r.u8());
      }
    }
    notifyListeners();
  }

  Future<void> refreshEdit() async {
    final f = await request(Msg.getPreset, [editBuffer]);
    _applyPresetData(f.reader);
    notifyListeners();
  }

  Future<void> refreshGlobals() async {
    final f = await request(Msg.getGlobals, []);
    final r = f.reader;
    final n = r.u8();
    globals = {for (var i = 0; i < n; i++) r.u8(): r.f32()};
    notifyListeners();
  }

  // ---------------------------------------------------------------- editing
  Timer? _paramTimer;
  final Map<(int, int), double> _paramQueue = {};

  /// Knob moved: updates the screen now, sends at most ~30 times a second.
  void setParam(int slot, int param, double value) {
    final e = edit;
    final d = e == null ? null : block(e.slots[slot].typeId);
    if (e == null || d == null || param >= d.params.length) return;
    final v = d.params[param].clamp(value);
    e.slots[slot].values[param] = v;
    dirty = true;
    _paramQueue[(slot, param)] = v;
    _paramTimer ??= Timer(const Duration(milliseconds: 33), _flushParams);
    notifyListeners();
  }

  /// Finger lifted: send the final value immediately.
  void commitParam() {
    grabbed = null;
    _flushParams();
  }

  void _flushParams() {
    _paramTimer?.cancel();
    _paramTimer = null;
    _paramQueue.forEach((k, v) {
      final w = ByteWriter()
        ..u8(k.$1)
        ..u8(k.$2)
        ..f32(v);
      _sendNoReply(Msg.setParam, w.take());
    });
    _paramQueue.clear();
  }

  Future<void> _guard(Future<void> Function() fn) async {
    try {
      await fn();
    } catch (e) {
      error = e.toString();
      notifyListeners();
      rethrow;
    }
  }

  Future<void> loadPreset(int i) => _guard(() async {
        _flushParams();
        await request(Msg.loadPreset, [i]);
        current = i;
        await refreshEdit();
      });

  Future<void> step(int delta) => loadPreset((current + delta) % presetCount);

  Future<void> saveTo(int i) => _guard(() async {
        _flushParams();
        await request(Msg.savePreset, [i, 0], timeout: const Duration(seconds: 3));
        current = i;
        dirty = false;
        await refreshPresetList();
      });

  Future<void> revert() => loadPreset(current);

  Future<void> rename(int i, String name) => _guard(() async {
        await request(Msg.renamePreset, [i, ...(ByteWriter()..str(name, 24)).take()]);
        if (i == current) edit?.name = name;
        await refreshPresetList();
      });

  Future<void> movePreset(int from, int to) => _guard(() async {
        await request(Msg.movePreset, [from, to]);
        await refreshPresetList();
      });

  Future<void> setBlock(int slot, int typeId) => _guard(() async {
        _flushParams();
        await request(Msg.setBlock, [slot, typeId & 0xFF, typeId >> 8]);
        await refreshEdit();
      });

  Future<void> toggleBlock(int slot) => _guard(() async {
        final s = edit!.slots[slot];
        final on = !s.enabled;
        s.enabled = on;
        notifyListeners();
        await request(Msg.setBlockEnabled, [slot, on ? 1 : 0]);
        dirty = true;
      });

  Future<void> moveBlock(int from, int to) => _guard(() async {
        _flushParams();
        await request(Msg.moveBlock, [from, to]);
        await refreshEdit();
      });

  Future<void> toggleFavorite() => _guard(() async {
        final fav = !(edit?.favorite ?? false);
        await request(Msg.setPresetField, [4, ...(ByteWriter()..f32(fav ? 1 : 0)).take()]);
        edit!.flags = fav ? (edit!.flags | 1) : (edit!.flags & ~1);
        dirty = true;
        notifyListeners();
      });

  Future<void> setGlobal(int key, double v) => _guard(() async {
        await request(Msg.setGlobal, [key, ...(ByteWriter()..f32(v)).take()]);
        globals[key] = v;
        notifyListeners();
      });

  Future<void> setTuner(bool on) => _guard(() async {
        await request(Msg.tuner, [on ? 1 : 0]);
        tunerOn = on;
        if (!on) tuner = null;
        notifyListeners();
      });

  /// Level meters stream while the Device screen is open. Best effort: failures are ignored.
  Future<void> setMeters(bool on) async {
    try {
      await request(Msg.setGlobal, [GlobalKeys.meterOn, ...(ByteWriter()..f32(on ? 1 : 0)).take()]);
    } catch (_) {}
  }

  void clearError() {
    error = null;
    notifyListeners();
  }
}
