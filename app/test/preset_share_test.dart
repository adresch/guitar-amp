import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:pocket_amp/client/amp_client.dart';
import 'package:pocket_amp/cloud/preset_json.dart';
import 'package:pocket_amp/protocol/protocol.dart';
import 'package:pocket_amp/share/preset_share.dart';
import 'package:pocket_amp/transport/simulated_amp.dart';

void main() {
  late AmpClient c;

  setUp(() async {
    final sim = SimulatedAmp(File('assets/firmware_catalog.json').readAsStringSync())..latency = Duration.zero;
    c = AmpClient();
    await c.connect(sim);
    expect(c.state, LinkState.ready, reason: c.error);
  });

  String fileKey(String block) =>
      c.catalog.firstWhere((b) => b.key == block).params.firstWhere((p) => p.unit == Units.file).key;

  test('a preset on the amp survives the code and the file, values and all', () async {
    final p = await c.readPreset(0);
    final ex = exportPreset(p, c, song: 'Wonderwall', artist: 'Oasis');
    expect(ex.code, startsWith(shareCodePrefix));
    expect(ex.code.length, lessThan(1200), reason: 'small enough for a QR code');

    for (final text in [ex.code, 'Try this one: ${ex.code} 🎸', utf8.decode(ex.fileBytes)]) {
      final j = decodeShared(text);
      expect(j['song'], 'Wonderwall');
      expect(j['artist'], 'Oasis');
      final back = presetFromJson(j, c);
      expect(back.skipped, isEmpty);
      expect(back.preset.name, p.name);
      expect(back.preset.tempoX10, p.tempoX10);
      for (var s = 0; s < slotCount; s++) {
        expect(back.preset.slots[s].typeId, p.slots[s].typeId);
        expect(back.preset.slots[s].enabled, p.slots[s].enabled);
        for (var k = 0; k < maxParams; k++) {
          expect(back.preset.slots[s].values[k], closeTo(p.slots[s].values[k], 0.001));
        }
      }
    }
    expect(ex.fileName, '${p.name}.pamp');
  });

  test('files on this amp stay behind, and the sender is told', () {
    final ex = exportJson({
      'name': 'My IR',
      'slots': [
        {'block': 'amp.capture', 'params': {fileKey('amp.capture'): 3}},
        {'block': 'amp.albion', 'params': {'drive': 6}},
        {'block': 'cab.ir', 'params': {fileKey('cab.ir'): 7, 'cab': 2}},
      ],
    }, c);
    final slots = ex.preset['slots'] as List;
    expect(slots.map((s) => s['block']), ['amp.albion', 'cab.ir']);
    expect((slots[1]['params'] as Map).containsKey(fileKey('cab.ir')), isFalse);
    expect((slots[1]['params'] as Map)['cab'], 2);
    expect(ex.notes, hasLength(2));
  });

  test('broken or foreign input gives a readable error', () {
    final good = exportJson({'name': 'X', 'slots': [{'block': 'amp.albion', 'params': {}}]}, c).code;
    for (final bad in [
      '',
      'hello',
      good.substring(0, good.length - 6),
      'pamp1:!!!',
      '{"format": "pocket-amp-preset", "version": 2, "preset": {}}',
      '{"name": "no slots"}',
      '{not json',
    ]) {
      expect(() => decodeShared(bad), throwsFormatException, reason: bad);
    }
  });
}
