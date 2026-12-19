// Key-based preset JSON (the server's library format) <-> the amp's binary Preset, using the
// catalog the amp reports, so block and parameter order always match the firmware.
import '../client/amp_client.dart';
import '../protocol/protocol.dart';

class PresetConversion {
  final Preset preset;
  /// Blocks or parameters the amp doesn't know (newer or older firmware than the server's catalog).
  final List<String> skipped;
  PresetConversion(this.preset, this.skipped);
}

double _num(Object? v, double d) => v is num && v.isFinite ? v.toDouble() : d;

PresetConversion presetFromJson(Map<String, dynamic> j, AmpClient c) {
  final byKey = {for (final b in c.catalog) b.key: b};
  final skipped = <String>[];
  final slots = <Slot>[];
  for (final s in (j['slots'] as List? ?? const [])) {
    if (s is! Map || slots.length >= slotCount) continue;
    final key = '${s['block']}';
    final d = byKey[key];
    if (d == null) {
      skipped.add(key);
      continue;
    }
    final given = (s['params'] as Map?) ?? const {};
    final values = List<double>.filled(maxParams, 0);
    for (var i = 0; i < d.params.length && i < maxParams; i++) {
      final p = d.params[i];
      values[i] = p.clamp(_num(given[p.key], p.def));
    }
    for (final k in given.keys) {
      if (d.paramIndex('$k') < 0) skipped.add('${d.name}: $k');
    }
    slots.add(Slot(d.typeId, s['enabled'] != false, values));
  }
  while (slots.length < slotCount) {
    slots.add(Slot.empty());
  }
  var name = '${j['name'] ?? 'Untitled'}'.trim();
  if (name.length > 23) name = name.substring(0, 23);
  final tempo = (_num(j['tempo_bpm'], 120) * 10).round().clamp(300, 3000);
  final level = _num(j['level_db'], 0).clamp(-20.0, 6.0).toDouble();
  return PresetConversion(Preset(name: name, tempoX10: tempo, levelDb: level, slots: slots), skipped);
}

Map<String, dynamic> presetToJson(Preset p, AmpClient c) => {
      'name': p.name,
      'tempo_bpm': p.tempoX10 / 10,
      'level_db': p.levelDb,
      'slots': [
        for (final s in p.slots)
          if (!s.isEmpty && c.block(s.typeId) != null)
            {
              'block': c.block(s.typeId)!.key,
              'enabled': s.enabled,
              'params': {
                for (var i = 0; i < c.block(s.typeId)!.params.length && i < maxParams; i++)
                  c.block(s.typeId)!.params[i].key: s.values[i],
              },
            },
      ],
    };
