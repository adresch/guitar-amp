@TestOn('mac-os')
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:pocket_amp/protocol/protocol.dart';
import 'package:pocket_amp/transport/usb_serial_macos.dart';

void main() {
  test('macOS serial port: frames go out and come back unchanged, log lines are skipped', () async {
    final py = await Process.start('python3', ['test/tools/pty_echo.py']);
    final path = await py.stdout.transform(utf8.decoder).transform(const LineSplitter()).first;
    final t = MacUsb(path);
    final got = <Uint8List>[];
    final sub = t.frames.listen(got.add);
    await t.connect();

    // Bytes a terminal in its normal mode would change or swallow: CR, LF, Ctrl-C, XON/XOFF, 0x00 and 0xFF.
    final payload = Uint8List.fromList([0x0D, 0x0A, 0x03, 0x11, 0x13, 0x00, 0xFF, 0x7F, ...List.generate(500, (i) => i & 0xFF)]);
    final frames = [
      Frame(Msg.ping, 1, Uint8List(0)).encode(),
      Frame(Msg.fileChunk, 2, payload).encode(),
      Frame(Msg.setParam, 3, Uint8List.fromList([1, 2, 3, 4, 5, 6])).encode(),
    ];
    for (final f in frames) {
      await t.send(f);
    }
    final deadline = DateTime.now().add(const Duration(seconds: 5));
    while (got.length < frames.length && DateTime.now().isBefore(deadline)) {
      await Future<void>.delayed(const Duration(milliseconds: 20));
    }
    expect(got.length, frames.length);
    for (var i = 0; i < frames.length; i++) {
      expect(got[i], frames[i]);
    }
    await t.disconnect();
    await sub.cancel();
    py.stdin.writeln();
    await py.stdin.close();
    expect(await py.exitCode.timeout(const Duration(seconds: 5)), 0);
  }, timeout: const Timeout(Duration(seconds: 30)));
}
