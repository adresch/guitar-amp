import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:pocket_amp/client/amp_client.dart';
import 'package:pocket_amp/protocol/protocol.dart';
import 'package:pocket_amp/transport/simulated_amp.dart';

void main() {
  test('CRC matches the firmware (CRC-16/CCITT-FALSE)', () {
    expect(crc16('123456789'.codeUnits), 0x29B1);
    // the PING example in docs/esp32-firmware.md
    expect(Frame(Msg.ping, 1, Uint8List(0)).encode(), [0x03, 0x01, 0x00, 0x00, 0x2C, 0x28]);
  });

  test('frames round-trip and corruption is rejected', () {
    final f = Frame(Msg.setParam, 9, Uint8List.fromList([1, 2, 3, 4, 5, 6])).encode();
    final d = Frame.decode(f)!;
    expect(d.type, Msg.setParam);
    expect(d.seq, 9);
    expect(d.payload, [1, 2, 3, 4, 5, 6]);
    f[5] ^= 1;
    expect(Frame.decode(f), isNull);
  });

  test('BLE fragmentation round-trips at every MTU', () {
    for (final mtu in [23, 185, 247]) {
      final frag = Fragmenter(), re = Reassembler();
      final frame = Uint8List.fromList(List.generate(529, (i) => i * 7 & 0xFF));
      Uint8List? out;
      for (final p in frag.split(frame, mtu)) {
        expect(p.length, lessThanOrEqualTo(mtu - 3));
        out = re.add(p) ?? out;
      }
      expect(out, frame);
    }
  });

  test('preset encodes to the firmware layout (520 bytes)', () {
    final p = Preset(name: 'Plexi crunch', levelDb: -3)..slots[2] = Slot(0x0302, true, List.generate(10, (i) => i / 2));
    final b = p.encode();
    expect(b.length, presetSize);
    final q = Preset.decode(ByteReader(b));
    expect(q.name, 'Plexi crunch');
    expect(q.levelDb, -3);
    expect(q.slots[2].typeId, 0x0302);
    expect(q.slots[2].values[3], 1.5);
  });

  test('client connects to the simulated amp and edits', () async {
    final json = File('assets/firmware_catalog.json').readAsStringSync();
    final sim = SimulatedAmp(json)..latency = Duration.zero;
    final c = AmpClient();
    await c.connect(sim);
    expect(c.state, LinkState.ready, reason: c.error);
    expect(c.catalog.length, 29); // 28 + the Capture amp (NAM)
    expect(c.presets[0]!.name, 'Sunday clean');
    expect(c.ampBlock!.key, 'amp.ranchero57');

    await c.loadPreset(2);
    expect(c.edit!.name, 'Plexi crunch');
    expect(c.ampBlock!.key, 'amp.albion');

    // second amp refused, like the firmware
    await expectLater(c.setBlock(6, 0x0303), throwsA(isA<AmpError>()));
    await c.setBlock(6, 0x0601);
    expect(c.edit!.slots[6].typeId, 0x0601);

    c.setParam(c.ampSlot, 0, 99);   // clamped to the range
    expect(c.edit!.slots[c.ampSlot].values[0], 10);
    c.commitParam();
    await c.saveTo(9);
    expect(c.presets[9]!.name, 'Plexi crunch');
    expect(c.dirty, isFalse);

    await c.setMeters(true);
    await Future<void>.delayed(const Duration(milliseconds: 300));
    expect(c.meterIn, greaterThan(-120), reason: 'level meters stream after setMeters');

    await c.setTuner(true);
    await Future<void>.delayed(const Duration(milliseconds: 200));
    expect(c.tuner?.hasSignal, isTrue);
    await c.disconnect();
  });
}
