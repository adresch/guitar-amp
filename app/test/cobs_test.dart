import 'dart:math';

import 'package:flutter_test/flutter_test.dart';
import 'package:pocket_amp/protocol/cobs.dart';

void main() {
  test('COBS round-trips, including zeros and 254+ byte runs', () {
    final rnd = Random(1);
    for (final n in [0, 1, 5, 253, 254, 255, 600, 1030]) {
      for (final zeros in [true, false]) {
        final data = List<int>.generate(n, (_) => zeros ? rnd.nextInt(3) : 1 + rnd.nextInt(255));
        final enc = cobsEncode(data);
        expect(enc.last, 0);
        expect(enc.sublist(0, enc.length - 1).contains(0), isFalse);
        expect(cobsDecode(enc.sublist(0, enc.length - 1)), data);
      }
    }
  });

  test('the USB stream parser separates frames from log text', () {
    final frames = <List<int>>[], lines = <String>[];
    final p = UsbStreamParser();
    final f1 = [0x7F, 3, 3, 0, 0, 0, 0, 0x12, 0x34];
    final bytes = [
      ...'  5000 audio: pot 43%\r\n'.codeUnits,
      0, ...cobsEncode(f1),
      ...'next line\r\n'.codeUnits,
    ];
    // Feed one byte at a time: USB packets split anywhere.
    for (final b in bytes) {
      p.add([b], frames.add, lines.add);
    }
    expect(frames, [f1]);
    expect(lines, ['  5000 audio: pot 43%', 'next line']);
  });
}
