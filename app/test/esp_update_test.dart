import 'dart:io';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:pocket_amp/client/amp_client.dart';
import 'package:pocket_amp/protocol/protocol.dart';
import 'package:pocket_amp/transport/simulated_amp.dart';

/// A fake ESP-IDF app image: magic 0xE9, and the version string where esp_app_desc_t keeps it.
Uint8List fakeEspImage(String version, int size) {
  final rng = math.Random(3);
  final b = Uint8List.fromList(List.generate(size, (_) => rng.nextInt(256)));
  b[0] = 0xE9;
  b.fillRange(0x30, 0x50, 0);
  b.setAll(0x30, version.codeUnits);
  return b;
}

void main() {
  final catalog = File('assets/firmware_catalog.json').readAsStringSync();

  test('Bluetooth firmware update goes through, resends a lost chunk and reconnects', () async {
    final amp = SimulatedAmp(catalog)
      ..latency = Duration.zero
      ..dropEspChunkOnce = 508 * 11; // a chunk in the second window goes missing once (508-byte chunks)
    final c = AmpClient();
    await c.connect(amp);
    expect(c.isReady, isTrue);
    expect(c.fwEsp, [0, 1, 0]);

    final image = fakeEspImage('0.3.2', 40 * 1024 + 123); // last window and last chunk both partial
    expect(firmwareTarget(image), FirmwareTarget.esp32);
    final stages = <String>[];
    var progress = 0.0;
    await c.updateEspFirmware(image,
        onStage: stages.add, onProgress: (v) => progress = v, restartWait: const Duration(milliseconds: 10));
    expect(stages, ['Preparing', 'Sending', 'Checking', 'Restarting']);
    expect(progress, 1.0);
    expect(amp.dropEspChunkOnce, isNull);
    expect(c.isReady, isTrue);
    expect(c.fwEsp, [0, 3, 2]);
    await c.disconnect();
  }, timeout: const Timeout(Duration(seconds: 60)));

  test('refuses an amp (Daisy) image and reports a damaged upload', () async {
    final amp = SimulatedAmp(catalog)..latency = Duration.zero;
    final c = AmpClient();
    await c.connect(amp);
    final daisy = Uint8List(64);
    ByteData.sublistView(daisy)
      ..setUint32(0, 0x20020000, Endian.little)
      ..setUint32(4, 0x24000101, Endian.little);
    expect(() => c.updateEspFirmware(daisy), throwsStateError);

    // A chunk damaged on the way: the SHA-256 no longer matches, END says CRC_MISMATCH and the
    // ESP32 keeps its firmware.
    await c.disconnect();
    await c.connect(_Corrupting(amp));
    await expectLater(c.updateEspFirmware(fakeEspImage('0.9.9', 5000), restartWait: Duration.zero),
        throwsA(isA<AmpError>().having((e) => e.status, 'status', Status.crcMismatch)));
    expect(c.fwEsp, [0, 1, 0]);
    await c.disconnect();
  }, timeout: const Timeout(Duration(seconds: 60)));
}

/// Flips a bit in the payload of the first ESP_FW_CHUNK, so the image's SHA-256 no longer matches.
class _Corrupting extends SimulatedAmp {
  _Corrupting(this._inner) : super('');
  final SimulatedAmp _inner;
  bool _done = false;
  @override
  String get name => _inner.name;
  @override
  Stream<Uint8List> get frames => _inner.frames;
  @override
  Stream<bool> get connected => _inner.connected;
  @override
  Future<void> connect() => _inner.connect();
  @override
  Future<void> disconnect() => _inner.disconnect();
  @override
  Future<void> send(Uint8List frame) {
    final f = Frame.decode(frame);
    if (!_done && f != null && f.type == Msg.espFwChunk) {
      _done = true;
      final p = Uint8List.fromList(f.payload)..[10] ^= 1;
      return _inner.send(Frame(f.type, f.seq, p).encode());
    }
    return _inner.send(frame);
  }
}
