// Hardware test: the app's client over the amp's USB framing (cobs.dart), through a TCP relay of
// the serial port. Skipped unless AMP_TCP is set, e.g. after
//   python firmware/tools/com_tcp.py COM8 5799        (a serial <-> TCP relay)
//   AMP_TCP=5799 flutter test test/usb_amp_test.dart
// The firmware update test also needs AMP_FW, the Daisy image to install (firmware/daisy/build/
// pocket_amp.bin), and checks the version afterwards when AMP_FW_VERSION (e.g. 0.3.0) is set.
import 'dart:async';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:pocket_amp/client/amp_client.dart';
import 'package:pocket_amp/protocol/cobs.dart';
import 'package:pocket_amp/protocol/ir_file.dart';
import 'package:pocket_amp/transport/transport.dart';

class _TcpUsb implements AmpTransport {
  _TcpUsb(this.port);
  final int port;
  late Socket _s;
  final _parser = UsbStreamParser();
  final _frames = StreamController<Uint8List>.broadcast();
  final _connected = StreamController<bool>.broadcast();
  final lines = <String>[];
  @override
  String get name => 'amp over USB (TCP relay)';
  @override
  Stream<Uint8List> get frames => _frames.stream;
  @override
  Stream<bool> get connected => _connected.stream;
  @override
  Future<void> connect() async {
    _s = await Socket.connect('127.0.0.1', port);
    _s.listen((d) => _parser.add(d, _frames.add, lines.add));
  }

  @override
  Future<void> send(Uint8List frame) async => _s.add([0, ...cobsEncode(frame)]);
  @override
  Future<void> disconnect() async => _s.destroy();
}

void main() {
  final port = int.tryParse(Platform.environment['AMP_TCP'] ?? '');
  test('connects to the real amp over USB framing', () async {
    final t = _TcpUsb(port!);
    final c = AmpClient();
    await c.connect(t);
    expect(c.error, isNull);
    expect(c.isReady, isTrue);
    // ignore: avoid_print
    print('fw ${c.fwDaisy.join('.')}, ${c.catalog.length} blocks, preset ${c.current + 1} '
        '"${c.edit?.name}", files supported ${c.filesSupported}, IRs ${c.irs.map((f) => f.name).toList()}, '
        'log lines seen ${t.lines.length}');
    expect(c.catalog, isNotEmpty);
    expect(c.filesSupported, isTrue);

    // Upload a 1500-sample IR through the app's windowed upload (6 KB, 24 chunks), then delete it.
    final ir = makePair([for (var i = 0; i < 1500; i++) i == 0 ? 1.0 : (i.isEven ? 0.3 : -0.2) / (i + 1)]);
    var progressSeen = 0.0;
    final sw = Stopwatch()..start();
    final id = await c.uploadIr('usb test', ir, onProgress: (v) => progressSeen = v);
    // ignore: avoid_print
    print('uploaded ${ir.length} B as ${id.toRadixString(16)} in ${sw.elapsedMilliseconds} ms');
    expect(progressSeen, 1.0);
    expect(c.irs.any((f) => f.id == id && f.name == 'usb test'), isTrue);
    await c.deleteFile(id);
    expect(c.irs.any((f) => f.id == id), isFalse);
    await c.disconnect();
  }, timeout: const Timeout(Duration(seconds: 60)), skip: port == null ? 'set AMP_TCP' : false);

  final fw = Platform.environment['AMP_FW'];
  test('updates the amp firmware and reconnects', () async {
    final t = _TcpUsb(port!);
    final c = AmpClient();
    await c.connect(t);
    expect(c.isReady, isTrue);
    final before = c.fwDaisy.join('.');
    final image = File(fw!).readAsBytesSync();
    final stages = <String>[];
    var progress = 0.0;
    final sw = Stopwatch()..start();
    await c.updateFirmware(image, onStage: stages.add, onProgress: (v) => progress = v);
    // ignore: avoid_print
    print('firmware $before -> ${c.fwDaisy.join('.')}: ${image.length} B, stages $stages, '
        '${sw.elapsedMilliseconds} ms in all');
    expect(stages, ['Sending', 'Checking', 'Installing', 'Restarting']);
    expect(progress, 1.0);
    expect(c.isReady, isTrue);
    final want = Platform.environment['AMP_FW_VERSION'];
    if (want != null) expect(c.fwDaisy.join('.'), want);
    await c.disconnect();
  }, timeout: const Timeout(Duration(seconds: 120)), skip: port == null || fw == null ? 'set AMP_TCP and AMP_FW' : false);

  final espFw = Platform.environment['AMP_ESP_FW'];
  test('updates the Bluetooth (ESP32) firmware through the Daisy and reconnects', () async {
    final t = _TcpUsb(port!);
    final c = AmpClient();
    await c.connect(t);
    expect(c.isReady, isTrue);
    final before = c.fwEsp.join('.');
    final image = File(espFw!).readAsBytesSync();
    final stages = <String>[];
    var progress = 0.0;
    final sw = Stopwatch()..start();
    await c.updateEspFirmware(image, onStage: stages.add, onProgress: (v) => progress = v);
    // ignore: avoid_print
    print('ESP32 firmware $before -> ${c.fwEsp.join('.')}: ${image.length} B, ${sw.elapsedMilliseconds} ms in all');
    expect(stages, ['Preparing', 'Sending', 'Checking', 'Restarting']);
    expect(progress, 1.0);
    expect(c.isReady, isTrue);
    await c.disconnect();
  }, timeout: const Timeout(Duration(seconds: 180)), skip: port == null || espFw == null ? 'set AMP_TCP and AMP_ESP_FW' : false);
}
