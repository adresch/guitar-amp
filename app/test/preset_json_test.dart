import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:pocket_amp/client/amp_client.dart';
import 'package:pocket_amp/cloud/preset_json.dart';
import 'package:pocket_amp/transport/simulated_amp.dart';

void main() {
  test('library JSON -> amp preset -> JSON, and writing it to the amp', () async {
    final sim = SimulatedAmp(File('assets/firmware_catalog.json').readAsStringSync())..latency = Duration.zero;
    final c = AmpClient();
    await c.connect(sim);
    expect(c.state, LinkState.ready, reason: c.error);

    final json = {
      'name': 'A name that is far too long for the amp',
      'tempo_bpm': 148,
      'level_db': -2,
      'slots': [
        {'block': 'dyn.comp', 'enabled': true, 'params': {'sustain': 3}},
        {'block': 'amp.albion', 'enabled': true, 'params': {'drive': 42, 'bogus': 1}},
        {'block': 'fx.future', 'enabled': true, 'params': {}},
        {'block': 'rev.plate', 'enabled': false, 'params': {'mix': 15}},
      ],
    };
    final conv = presetFromJson(json, c);
    final p = conv.preset;
    expect(p.name.length, 23);
    expect(p.tempoX10, 1480);
    expect(p.slots.where((s) => !s.isEmpty).length, 3);
    expect(conv.skipped, containsAll(['fx.future', 'Albion JTM: bogus']));
    final amp = c.catalog.firstWhere((b) => b.key == 'amp.albion');
    expect(p.slots[1].values[amp.paramIndex('drive')], 10);            // clamped
    expect(p.slots[1].values[amp.paramIndex('bass')], amp.params[amp.paramIndex('bass')].def);
    expect(p.slots[2].enabled, false);

    final back = presetToJson(p, c);
    expect((back['slots'] as List).map((s) => s['block']), ['dyn.comp', 'amp.albion', 'rev.plate']);

    await c.writePreset(10, p);
    expect(c.current, 10);
    expect(c.presets[10]!.name, p.name);
    expect(c.edit!.slots[1].typeId, amp.typeId);
    await c.disconnect();
  });
}
