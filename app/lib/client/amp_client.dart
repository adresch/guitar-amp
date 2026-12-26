// App-side state and protocol logic. Screens read from it and call its actions.
import 'dart:async';
import 'dart:math' as math;

import 'package:crypto/crypto.dart' show sha256;
import 'package:flutter/foundation.dart';

import '../protocol/ir_file.dart';
import '../protocol/namb.dart';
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

  /// Cab IRs on the amp (empty on firmware without file transfer).
  List<AmpFile> irs = [];
  /// Neural captures (NAM A2-Lite) on the amp, for the Capture amp block.
  List<AmpFile> captures = [];
  bool filesSupported = false;
  /// From the last PRESET_DATA: file parameters (IRs) pointing at files the amp no longer has.
  int missingFiles = 0;

  /// The IR ID is set but the file isn't on the amp: that Cab plays its built-in model.
  bool irMissing(int id) => id != 0 && filesSupported && !irs.any((f) => f.id == id);

  /// Cabs in the edit buffer whose IR is missing (checked against the file list when known).
  int get missingIrCount {
    final e = edit;
    if (e == null) return 0;
    if (!filesSupported) return missingFiles;
    var n = 0;
    for (final s in e.slots) {
      final d = block(s.typeId);
      final i = d?.paramIndex('ir') ?? -1;
      if (i >= 0 && irMissing(s.values[i].round())) n++;
    }
    return n;
  }

  /// The capture ID is set but the file isn't on the amp: that Capture block passes the guitar through.
  bool captureMissing(int id) => id != 0 && filesSupported && !captures.any((f) => f.id == id);
  String captureName(int id) =>
      captures.where((f) => f.id == id).firstOrNull?.name ?? 'Missing capture ${id.toRadixString(16)}';

  String irName(int id) => irs.where((f) => f.id == id).firstOrNull?.name ?? 'Missing IR ${id.toRadixString(16)}';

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
      await refreshFiles();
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
      case Msg.fileAdded:
        unawaited(refreshFiles());
      case Msg.levelMeter:
        meterIn = r.i8();
        meterOut = r.i8();
      case Msg.fwProgress:   // target, stage (1 receiving, 2 verifying, 3 installing, 4 done, 255 failed), pct
        r.u8();
        final stage = r.u8();
        if ((stage == 4 || stage == 255) && !(_fwDone?.isCompleted ?? true)) _fwDone!.complete(stage);
        return;
      default:
        return;
    }
    notifyListeners();
  }

  void _applyPresetData(ByteReader r) {
    current = r.u8();
    dirty = r.u8() != 0;
    missingFiles = r.u8();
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

  /// A stored preset as it is on the amp, without loading it (the edit buffer stays as it is).
  Future<Preset> readPreset(int i) async {
    final r = (await request(Msg.getPreset, [i])).reader;
    r.u8(); // index
    r.u8(); // dirty
    r.u8(); // missing files
    return Preset.decode(r);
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

  /// Stores a whole preset (e.g. from the song library) in slot [i] and plays it. The amp checks the
  /// chain limits and refuses it (CPU_LIMIT / BAD_ARG) without changing anything if it doesn't fit.
  Future<void> writePreset(int i, Preset p) => _guard(() async {
        _flushParams();
        await request(Msg.savePreset, [i, 1, ...p.encode()], timeout: const Duration(seconds: 3));
        await request(Msg.loadPreset, [i]);
        current = i;
        await refreshPresetList();
        await refreshEdit();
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

  // ---------------------------------------------------------------- files
  /// Best effort: older amp firmware answers "not supported" and the list stays empty.
  Future<void> refreshFiles() async {
    try {
      irs = await _listFiles(FileKind.ir);
      captures = await _listFiles(FileKind.capture);
      filesSupported = true;
    } catch (_) {
      filesSupported = false;
    }
    notifyListeners();
  }

  Future<List<AmpFile>> _listFiles(int kind) async {
    final list = <AmpFile>[];
    var first = 0, total = 1;
    while (first < total) {
      final f = await request(Msg.fileList, [kind, first & 0xFF, first >> 8]);
      if (f.type != Msg.fileListResp) break;
      final r = f.reader;
      r.u8();
      total = r.u16();
      r.u16();
      final n = r.u8();
      for (var i = 0; i < n; i++) {
        list.add(AmpFile(r.u32(), r.u32(), r.str(32)));
      }
      if (n == 0) break;
      first += n;
    }
    return list;
  }

  /// Uploads a file (FILE_BEGIN, FILE_CHUNKs 8 at a time, FILE_END). Returns its file ID.
  Future<int> uploadFile(int kind, String name, Uint8List data, {void Function(double)? onProgress}) async {
    final t = _t;
    if (t == null) throw StateError('Not connected');
    final begin = await request(
        Msg.fileBegin, (ByteWriter()..u8(kind)..u32(data.length)..u32(crc32(data))..str(name, 32)).take(),
        timeout: const Duration(seconds: 3));
    var chunk = ByteData.sublistView(begin.payload).getUint16(1, Endian.little);
    if (chunk == 0) chunk = 128;
    await _sendChunks(Msg.fileChunk, data, chunk, onProgress);
    await request(Msg.fileEnd, [], timeout: const Duration(seconds: 5));
    await refreshFiles();
    return fileId(data);
  }

  /// Sends [data] as `offset u32 · bytes` chunks of [type], 8 at a time. The amp ACKs the chunk that
  /// ends each 8-chunk window and the last chunk, plus any chunk that fails; a window without its ACK
  /// is sent again (the amp accepts a chunk it already has).
  Future<void> _sendChunks(int type, Uint8List data, int chunk, void Function(double)? onProgress) async {
    final t = _t;
    if (t == null) throw StateError('Not connected');
    final offsets = [for (var o = 0; o < data.length; o += chunk) o];
    for (var w = 0; w < offsets.length; w += 8) {
      final window = offsets.sublist(w, math.min(w + 8, offsets.length));
      for (var attempt = 0;; attempt++) {
        final waits = <Completer<Frame>>[];
        final seqs = <int>[];
        for (final o in window) {
          _seq = _seq % 255 + 1;
          final c = Completer<Frame>();
          _pending[_seq] = c;
          waits.add(c);
          seqs.add(_seq);
          final w8 = ByteWriter()
            ..u32(o)
            ..bytes(data.sublist(o, math.min(o + chunk, data.length)));
          await t.send(Frame(type, _seq, w8.take()).encode());
        }
        // The amp ACKs the chunk that ends each 8-chunk window (and the file's last chunk), plus
        // any chunk that fails.
        try {
          await waits.last.future.timeout(const Duration(seconds: 3));
        } on TimeoutException {
          if (attempt >= 3) rethrow;
          continue;
        } finally {
          for (final s in seqs) {
            _pending.remove(s);
          }
        }
        int? failed;
        for (final c in waits.where((c) => c.isCompleted)) {
          final f = await c.future;
          if (f.type == Msg.ack && f.payload.isNotEmpty && f.payload[0] != Status.ok) failed ??= f.payload[0];
        }
        // "wrong state": a chunk before it went missing, so the amp refused the ones after: send the
        // window again.
        if (failed == Status.wrongState && attempt < 3) continue;
        if (failed != null) throw AmpError(failed);
        break;
      }
      onProgress?.call(math.min(1.0, (w + window.length) * chunk / data.length));
    }
  }

  // ---------------------------------------------------------------- firmware update (§4.9)
  Completer<int>? _fwDone;

  /// Updates the amp's own (Daisy) firmware: sends the image, which the amp checks (SHA-256) and
  /// installs, then waits for the amp to restart and connects again. [onStage] gets 'Sending',
  /// 'Checking', 'Installing' and 'Restarting'; [onProgress] the share sent.
  Future<void> updateFirmware(Uint8List image,
      {void Function(String)? onStage, void Function(double)? onProgress}) async {
    final t = _t;
    if (t == null) throw StateError('Not connected');
    if (firmwareTarget(image) != FirmwareTarget.daisy) throw StateError('This is not an amp (Daisy) firmware file');
    onStage?.call('Sending');
    final begin = await request(
        Msg.fwBegin, (ByteWriter()..u8(1)..u32(image.length)..bytes(sha256.convert(image).bytes)).take(),
        timeout: const Duration(seconds: 3));
    var chunk = ByteData.sublistView(begin.payload).getUint16(1, Endian.little);
    if (chunk == 0) chunk = 256;
    await _sendChunks(Msg.fwChunk, image, chunk, onProgress);
    onStage?.call('Checking');
    _fwDone = Completer<int>();
    await request(Msg.fwEnd, [], timeout: const Duration(seconds: 6), retries: 0);
    onStage?.call('Installing');
    final stage = await _fwDone!.future.timeout(const Duration(seconds: 30));
    _fwDone = null;
    if (stage != 4) throw StateError('The amp could not install the update; it keeps its current firmware');

    // The amp restarts (its Bluetooth may restart with it): connect again.
    onStage?.call('Restarting');
    await Future<void>.delayed(const Duration(seconds: 4));
    for (var attempt = 0; attempt < 5; attempt++) {
      await connect(t);
      if (state == LinkState.ready) return;
      await Future<void>.delayed(const Duration(seconds: 3));
    }
    throw StateError('Updated, but the amp did not reconnect: connect to it again');
  }

  /// Updates the Bluetooth (ESP32) firmware (§4.10). Over Bluetooth the frames go straight to the
  /// ESP32; over USB the Daisy passes them through. The ESP32 writes the image to its spare slot,
  /// checks the SHA-256, reboots into it (rolling back on its own if it fails to start), and the
  /// app connects again. [onStage] gets 'Preparing', 'Sending', 'Checking' and 'Restarting'.
  Future<void> updateEspFirmware(Uint8List image,
      {void Function(String)? onStage,
      void Function(double)? onProgress,
      Duration restartWait = const Duration(seconds: 6)}) async {
    final t = _t;
    if (t == null) throw StateError('Not connected');
    if (firmwareTarget(image) != FirmwareTarget.esp32) throw StateError('This is not a Bluetooth (ESP32) firmware file');
    // BEGIN erases the ESP32's spare slot first, which takes several seconds; a retry would restart it.
    onStage?.call('Preparing');
    final begin = await request(
        Msg.espFwBegin, (ByteWriter()..u32(image.length)..bytes(sha256.convert(image).bytes)).take(),
        timeout: const Duration(seconds: 30), retries: 0);
    var chunk = 512; // an 8-chunk window fits the Daisy's and the ESP32's buffers
    if (begin.payload.length >= 3) {
      final max = ByteData.sublistView(begin.payload).getUint16(1, Endian.little);
      if (max > 0) chunk = math.min(chunk, max);
    }
    onStage?.call('Sending');
    await _sendChunks(Msg.espFwChunk, image, chunk, onProgress);
    onStage?.call('Checking');
    await request(Msg.espFwEnd, [], timeout: const Duration(seconds: 20), retries: 0);

    // The ESP32 reboots 0.5 s after its ACK. Over Bluetooth the link drops with it; over USB the
    // Daisy stays up and learns the new version from the ESP32's BT_INFO once it has started.
    onStage?.call('Restarting');
    await Future<void>.delayed(restartWait);
    for (var attempt = 0; attempt < 6; attempt++) {
      await connect(t);
      // Ready, and the Daisy already knows the ESP32's new version (or it has had 12 s to learn it).
      if (state == LinkState.ready && (fwEsp.any((x) => x != 0) || attempt >= 2)) break;
      await Future<void>.delayed(const Duration(seconds: 3));
    }
    if (state != LinkState.ready) throw StateError('Updated, but the amp did not reconnect: connect to it again');
  }

  /// Converts a WAV (or .pair) file and uploads it as a cab IR. Returns its file ID.
  Future<int> uploadIr(String name, Uint8List file, {void Function(double)? onProgress}) =>
      uploadFile(FileKind.ir, name, irFromFile(file), onProgress: onProgress);

  /// Converts a .nam (or checks a .namb) and uploads it as a neural capture. Returns its file ID.
  /// Throws [CaptureFormatError] for files the amp can't run (A1 captures, other models).
  Future<int> uploadCapture(String name, Uint8List file, {void Function(double)? onProgress}) =>
      uploadFile(FileKind.capture, name, captureFromFile(file).namb, onProgress: onProgress);

  Future<void> deleteFile(int id) => _guard(() async {
        await request(Msg.fileDelete, (ByteWriter()..u32(id)).take(), timeout: const Duration(seconds: 3));
        await refreshFiles();
      });

  void clearError() {
    error = null;
    notifyListeners();
  }
}
